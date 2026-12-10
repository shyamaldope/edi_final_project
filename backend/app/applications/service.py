"""Application preparation workspace (master prompt: application journey + tracking).

Journey for one scheme:
  select scheme -> confirm eligibility (rule engine) -> check documents -> map each
  rule field to its value and source document -> list missing fields -> preview ->
  explicit approval by the student -> hand-off to the OFFICIAL portal -> the student
  types the reference number the portal gave them -> the student records the status
  the portal shows.

What the app does NOT do, on purpose:
* It never submits to MahaDBT or any portal (no official submission API is available
  to us, and CLAUDE.md rule 8 forbids automating MahaDBT). The hand-off opens the
  official page; the student applies there, solving any CAPTCHA/OTP themselves.
* It never stores portal passwords and never invents a reference number or a status.
"""

import re
from datetime import date
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.applications.form_maps import form_for, map_ids_for
from app.consistency.checker import QualificationRecord
from app.consistency.service import user_report
from app.core.config import get_settings
from app.models import ApplicationRecord, Document, ProfileAnswer, User
from app.models.application import GOVERNMENT_STATUSES
from app.models.base import utcnow
from app.results.basis import value_status
from app.results.service import DISCLAIMER, answers_of, complete_profile, student_results
from app.rules.dsl import LocalizedText, SchemeDSL, iter_conditions
from app.rules.engine import DocumentCheck, EligibilityStatus, SchemeResult
from app.rules.profile import Profile
from app.rules.registry import load_registry
from app.schemes.versioning import published_schemes

REFERENCE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/._-]{2,59}$")
DOC_PROBLEMS = ("missing", "invalid", "not_provided")

# Application-only fields (not eligibility rules) needed when filling official portal forms.
# They come from the form maps (form_maps.yaml). None of them is sensitive: the full
# Aadhaar number, bank account number, OTP, password, signature and declarations are
# never stored (they are not in this list, so save_draft refuses them).
APP_ONLY_SPECS: dict[str, dict[str, Any]] = {
    "institution_name": {"type": "string", "section": "academic"},
    "father_name": {"type": "string", "section": "family_special"},
    "bank_aadhaar_seeded": {"type": "boolean", "section": "portal_readiness"},
    "otr_number": {"type": "string", "section": "portal_readiness"},
    "mahadbt_username_ready": {"type": "boolean", "section": "portal_readiness"},
    "taluka": {"type": "string", "section": "address"},
    "pincode": {"type": "string", "section": "address", "pattern": r"^[1-9]\d{5}$"},
    "parent_occupation": {"type": "string", "section": "family_special"},
    "udid_number": {"type": "string", "section": "category_income"},
    "disability_type": {"type": "string", "section": "category_income"},
    "udise_code": {"type": "string", "section": "academic", "pattern": r"^\d{11}$"},
    "hsc_roll_number": {"type": "string", "section": "academic"},
    "father_deceased": {"type": "boolean", "section": "family_special"},
    "parent_registered_labour": {"type": "boolean", "section": "family_special"},
    "parent_marginal_landholder": {"type": "boolean", "section": "family_special"},
    "hostel_accommodation_type": {
        "type": "enum",
        "section": "academic",
        "values": ["govt_institute", "private_rented"],
    },
    "previous_mahadbt_application_id": {"type": "string", "section": "portal_readiness"},
    "diploma_course": {"type": "string", "section": "academic"},
    "diploma_board": {"type": "string", "section": "academic"},
    "diploma_passing_year": {"type": "integer", "section": "academic", "min": 1980, "max": 2100},
    "diploma_percentage": {"type": "number", "section": "academic", "min": 0, "max": 100},
    # Per-qualification values read from the 10th / 12th marksheets (consistency checker
    # `_map_marksheets`), so a "Class 12 board" form field never gets the 10th board.
    "ssc_board": {
        "type": "enum",
        "section": "academic",
        "values": ["maharashtra_state_board", "cbse", "icse", "other"],
    },
    "ssc_passing_year": {"type": "integer", "section": "academic", "min": 1980, "max": 2100},
    "hsc_board": {
        "type": "enum",
        "section": "academic",
        "values": ["maharashtra_state_board", "cbse", "icse", "other"],
    },
    "hsc_passing_year": {"type": "integer", "section": "academic", "min": 1980, "max": 2100},
    "hsc_stream": {
        "type": "enum",
        "section": "academic",
        "values": ["science", "commerce", "arts", "vocational", "other"],
    },
}

# A full Aadhaar number typed into any text field is refused (CLAUDE.md rule 6).
AADHAAR_LIKE = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")


def check_app_only(name: str, value: Any) -> str | None:
    """None when the value is acceptable for this application-only field, else a code."""
    spec = APP_ONLY_SPECS[name]
    if value is None or value == "":
        return None
    if spec["type"] == "boolean":
        return None if isinstance(value, bool) else "bad_draft_value"
    if spec["type"] == "enum":
        return None if value in spec["values"] else "bad_draft_value"
    if spec["type"] in ("integer", "number"):
        # The apply page sends numbers for numeric inputs (it used to be refused here).
        if isinstance(value, bool) or not isinstance(value, int | float):
            return "bad_draft_value"
        if spec["type"] == "integer" and not float(value).is_integer():
            return "bad_draft_value"
        if not spec.get("min", float("-inf")) <= value <= spec.get("max", float("inf")):
            return "bad_draft_value"
        return None
    if not isinstance(value, str) or len(value) > 80:
        return "bad_draft_value"
    if AADHAAR_LIKE.search(value):
        return "sensitive_value"
    pattern = spec.get("pattern")
    if pattern and not re.fullmatch(pattern, value.strip()):
        return "bad_draft_value"
    return None


FIELD_SECTION: dict[str, str] = {
    "name": "personal",
    "date_of_birth": "personal",
    "gender": "personal",
    "domicile_state": "personal",
    "district": "personal",
    "aadhaar_last4": "personal",
    "category": "category_income",
    "caste": "category_income",
    "has_caste_validity": "category_income",
    "annual_family_income": "category_income",
    "disability_percentage": "category_income",
    "course_level": "academic",
    "course_stream": "academic",
    "degree_name": "academic",
    "course_year": "academic",
    "current_semester": "academic",
    "institution_type": "academic",
    "admission_type": "academic",
    "previous_marks_percentage": "academic",
    "is_hosteller": "academic",
    "is_professional_course": "academic",
    "gap_years": "academic",
    "diploma_course": "academic",
    "diploma_board": "academic",
    "diploma_passing_year": "academic",
    "diploma_percentage": "academic",
    "ssc_board": "academic",
    "ssc_passing_year": "academic",
    "hsc_board": "academic",
    "hsc_passing_year": "academic",
    "hsc_stream": "academic",
    "father_name": "family_special",
    "parent_listed_worker": "family_special",
    "ward_of_rpf_rpsf": "family_special",
    "swanath_hardship_category": "family_special",
    "is_orphan": "family_special",
}


class WorkflowError(Exception):
    """A step was requested out of order (e.g. hand-off before approval)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class FieldRow(BaseModel):
    field: str
    value: Any = None
    source: str | None = None  # document | typed | derived | draft | account
    document_type: str | None = None
    rule_result: str | None = None  # pass | fail | unknown for this field's rule(s)


class ApplicationField(BaseModel):
    field: str  # where the value comes from: a registry or application-only field
    form_key: str | None = None  # the field on the official form (form map key)
    type: str = "string"
    values: list[str] | None = None
    unit: str | None = None
    value: Any = None
    source: str | None = None  # document | typed | derived | draft | account
    document_type: str | None = None
    locked: bool = False
    required: bool = False
    rule_result: str | None = None
    # Section 3 status of the value: typed | from_document | issuer_signed | derived.
    # Never "candidate": an unconfirmed value is not put in the draft.
    value_status: str | None = None
    # How sure we are that the official form has this field (form map).
    verification: str = "unknown"
    source_url: str | None = None
    basis: str | None = None
    on_portal: bool = True  # listed under "You enter this on the portal"


class PortalOnlyField(BaseModel):
    """A field the student enters on the portal themselves; we never hold its value.

    sensitive: never stored (Aadhaar number, bank account, OTP, declarations...);
    otherwise a field we simply do not collect (mobile number, IFSC code)."""

    form_key: str
    section: str
    sensitive: bool


class ApplicationSection(BaseModel):
    key: str
    fields: list[ApplicationField]


class DetailedDocumentItem(BaseModel):
    key: str
    doc_type: str
    qualification_level: str | None = None
    title: str
    qualification_ref: str | None = None
    reason: str
    requirement: str  # mandatory | optional | conditional
    multiple: bool = False
    instructions: str
    supported_formats: list[str] = ["JPG", "PNG", "PDF"]
    max_size_mb: int = 5
    pack_max_kb: int = 500
    upload_status: str = "missing"  # missing | uploaded
    extraction_status: str = "not_started"  # not_started | processing | extracted | failed
    review_status: str = "pending"  # pending | needs_review | confirmed
    reused: bool = False


class Workspace(BaseModel):
    scheme_id: str
    scheme_version: int
    scheme_name: LocalizedText
    department: str | None
    portal: str | None = None
    official_link: str | None
    official_link_is_general: bool = False
    guideline_urls: list[dict[str, str | None]] = []
    verification_status: str
    last_verified: date | None
    application_window: dict[str, Any]
    eligibility: EligibilityStatus
    fields: list[FieldRow]
    sections: list[ApplicationSection] = []
    form_maps: list[str] = []  # which maps the form is built from
    portal_only: list[PortalOnlyField] = []  # sensitive: entered by the student only
    draft_data: dict[str, Any] = {}
    missing_fields: list[str]
    documents: list[DocumentCheck]
    detailed_checklist: list[DetailedDocumentItem] = []
    qualifications: list[QualificationRecord] = []
    manual_checks: list[str]  # clauses the student must confirm on the official page
    blockers: list[str]  # why approval is not possible yet
    can_approve: bool
    preparation_status: str = "not_started"
    # local progress (this app) vs. status on the official portal (student-reported)
    stage: str
    approved_at: str | None
    approval_stale: bool  # the details changed after approval: approve again
    # Approved and unchanged since: the autofill assistant may be used (Step 8).
    fill_ready: bool = False
    handed_off_at: str | None
    official_reference: str | None
    government_status: str
    government_status_note: str | None
    government_status_at: str | None
    history: list[dict[str, Any]]
    disclaimer: str = DISCLAIMER


def _scheme(db: Session, scheme_id: str) -> SchemeDSL:
    for scheme in published_schemes(db):
        if scheme.scheme_id == scheme_id:
            return scheme
    raise WorkflowError("scheme_not_found")


def _record(db: Session, user_id: int, scheme_id: str) -> ApplicationRecord | None:
    return db.scalar(
        select(ApplicationRecord).where(
            ApplicationRecord.user_id == user_id, ApplicationRecord.scheme_id == scheme_id
        )
    )


def _field_rows(result: SchemeResult, scheme: SchemeDSL) -> list[FieldRow]:
    rows: dict[str, FieldRow] = {}

    def walk(node: Any) -> None:
        if node.kind == "condition" and node.field:
            row = rows.setdefault(node.field, FieldRow(field=node.field))
            if node.found is not None and row.value is None:
                row.value = node.found
                src = node.value_source
                if src is not None:
                    row.source = (
                        "typed"
                        if src.method == "typed"
                        else ("derived" if src.method == "derived" else "document")
                    )
                    row.document_type = src.document_type
            # the weakest outcome wins: fail > unknown > pass
            order = {"fail": 0, "unknown": 1, "pass": 2}
            if row.rule_result is None or order[node.result] < order[row.rule_result]:
                row.rule_result = node.result
        for child in node.children:
            walk(child)

    walk(result.trace)
    for cond in iter_conditions(scheme.criteria):  # keep every rule field, even unseen
        rows.setdefault(cond.field, FieldRow(field=cond.field))
    # An empty field is listed only if the decision still needs it (e.g. not the
    # "border area" alternative when domicile = MH already satisfies the "any" group).
    needed = set(result.missing_fields)
    return [r for r in rows.values() if r.value is not None or r.field in needed]


def _window_blocker(scheme: SchemeDSL, today: date) -> str | None:
    window = scheme.application_window
    start = date.fromisoformat(str(window.start)) if window.start else None
    end = date.fromisoformat(str(window.end)) if window.end else None
    if start and today < start:
        return "window_not_open"
    if end and today > end:
        return "window_closed"
    return None


def _snapshot(
    fields: list[FieldRow],
    documents: list[DocumentCheck],
    sections: list["ApplicationSection"],
) -> dict[str, Any]:
    """What the student approved: rule values, documents and every draft value. Any
    change afterwards makes the approval stale (review gate, journey v2 Step 8)."""
    return {
        "fields": {f.field: f.value for f in fields},
        "documents": {d.type: d.document_id for d in documents},
        "draft": {f.form_key or f.field: f.value for s in sections for f in s.fields},
    }


def _preparation_status(
    record: ApplicationRecord | None,
    can_approve: bool,
    approval_stale: bool,
    blockers: list[str],
) -> str:
    if record is not None:
        if record.government_status in ("approved", "disbursed"):
            return "application_completed"
        if record.government_status != "not_reported" or record.official_reference:
            return "submitted_on_portal"
        if record.stage in ("approved", "handed_off") and not approval_stale:
            return "ready_to_apply"
    if "missing_fields" in blockers or "documents" in blockers:
        return "missing_information"
    if can_approve and record is not None:
        return "ready_for_review"
    if record is not None:
        return "preparation_in_progress"
    return "not_started"


SECTION_ORDER = (
    "personal",
    "address",
    "category_income",
    "academic",
    "family_special",
    "scheme",
    "bank",
    "portal_readiness",
)


def _value_for(
    source: str | None,
    profile_values: dict[str, Any],
    draft_data: dict[str, Any],
    user: User | None,
) -> tuple[Any, str | None, str | None, str | None]:
    """(value, source, value_status, document_type) for one form field.

    Only confirmed values are used (journey v2 decision 2): the profile is built from
    documents the student confirmed and answers they gave; the draft holds what they
    typed on this page; the account holds what they typed when registering.
    """
    if source is None:
        return None, None, None, None
    if source == "account.full_name":
        name = user.full_name if user else None
        return (name, "account", "typed", None) if name else (None, None, None, None)
    if source == "account.email":
        email = user.email if user else None
        return (email, "account", "typed", None) if email else (None, None, None, None)
    pv = profile_values.get(source)
    if pv is not None:
        status = value_status(pv.source.method)
        if status == "candidate":  # never put an unconfirmed value in a draft
            return None, None, None, None
        kind = {"typed": "typed", "derived": "derived"}.get(pv.source.method, "document")
        return pv.value, kind, status, pv.source.document_type
    if draft_data.get(source) is not None:
        return draft_data[source], "draft", "typed", None
    return None, None, None, None


def _build_sections(
    db: Session,
    user_id: int,
    scheme: SchemeDSL,
    result: SchemeResult,
    fields: list[FieldRow],
    draft_data: dict[str, Any],
    today: date,
) -> tuple[list[ApplicationSection], list[PortalOnlyField]]:
    """The draft: every field of the scheme's form map with its value and where it
    came from. Sensitive fields are returned separately and never get a value."""
    registry = load_registry()
    report = user_report(db, user_id, today)
    profile = complete_profile(report, answers_of(db, user_id))
    user = db.get(User, user_id)
    rule_outcomes = {f.field: f.rule_result for f in fields}
    needed = set(result.missing_fields)

    course_level_pv = profile.get("course_level")
    has_diploma = any(q.qualification_level == "diploma" for q in report.qualifications) or (
        course_level_pv is not None and course_level_pv.value == "diploma"
    )
    grouped: dict[str, list[ApplicationField]] = {k: [] for k in SECTION_ORDER}
    portal_only: list[PortalOnlyField] = []
    for ff in form_for(scheme):
        if ff.key.startswith("diploma_") and not has_diploma:
            continue
        if ff.sensitive or ff.from_ is None:
            portal_only.append(
                PortalOnlyField(form_key=ff.key, section=ff.section, sensitive=ff.sensitive)
            )
            continue
        name = ff.from_ or ff.key
        spec = registry.get(name)
        app_spec = APP_ONLY_SPECS.get(name, {})
        val, src, status, doc_type = _value_for(ff.from_, profile.values, draft_data, user)
        values = spec.values if spec and spec.values else app_spec.get("values")
        grouped.setdefault(ff.section, []).append(
            ApplicationField(
                field=name,
                form_key=ff.key,
                type=spec.type if spec else str(app_spec.get("type", "string")),
                values=[str(v) for v in values] if values else None,
                unit=spec.unit if spec else None,
                value=val,
                source=src,
                document_type=doc_type,
                # values from a confirmed document are changed on the document, not here
                # (the account name and email are changed in account settings)
                locked=src in ("document", "derived") or name.startswith("account."),
                required=name in needed or ff.key in ("applicant_name", "bank_aadhaar_seeded"),
                rule_result=rule_outcomes.get(name),
                value_status=status,
                verification=ff.verification,
                source_url=ff.source_url,
                basis=ff.basis,
                on_portal=ff.on_portal,
            )
        )
    sections = [ApplicationSection(key=k, fields=v) for k, v in grouped.items() if v]
    return sections, portal_only


def _doc_statuses(
    docs: list[Document],
) -> tuple[str, str, str, bool]:
    if not docs:
        return "missing", "not_started", "pending", False
    latest = docs[-1]
    ext = (
        "failed"
        if latest.status == "failed"
        else ("extracted" if latest.status == "ready" else "processing")
    )
    rev = (
        "confirmed"
        if any(d.confirmed for d in docs)
        else ("needs_review" if latest.status == "ready" else "pending")
    )
    return "uploaded", ext, rev, any(d.confirmed for d in docs)


def _detailed_checklist(
    db: Session,
    user_id: int,
    scheme: SchemeDSL,
    profile: Profile,
    qualifications: list[QualificationRecord],
) -> list[DetailedDocumentItem]:
    settings = get_settings()
    all_docs = list(
        db.scalars(select(Document).where(Document.user_id == user_id).order_by(Document.id))
    )
    by_type: dict[str, list[Document]] = {}
    for d in all_docs:
        if d.doc_type:
            by_type.setdefault(d.doc_type, []).append(d)
    qual_by_level: dict[str, list[QualificationRecord]] = {}
    for q in qualifications:
        qual_by_level.setdefault(q.qualification_level, []).append(q)

    # Profile.get returns a ProfileValue: use its .value (it used to compare the whole
    # object, so the course level was never recognised and marksheet rules misfired).
    level_pv = profile.get("course_level")
    course_level = str(level_pv.value) if level_pv is not None and level_pv.value else ""
    year_pv = profile.get("course_year")
    course_year = year_pv.value if year_pv is not None else None
    has_diploma = "diploma" in qual_by_level or course_level == "diploma"
    items: list[DetailedDocumentItem] = []

    def add_marksheet(
        level: str,
        title: str,
        ref: str,
        req: str,
        instructions: str,
        reason: str,
        multiple: bool = False,
    ) -> None:
        q_ids = {q.document_id for q in qual_by_level.get(level, [])}
        matched_docs = [d for d in by_type.get("marksheet", []) if d.id in q_ids]
        up, ext, rev, reused = _doc_statuses(matched_docs)
        items.append(
            DetailedDocumentItem(
                key=f"marksheet:{level}",
                doc_type="marksheet",
                qualification_level=level,
                title=title,
                qualification_ref=ref,
                reason=reason,
                requirement=req,
                multiple=multiple,
                instructions=instructions,
                max_size_mb=settings.doc_max_mb,
                pack_max_kb=settings.pack_max_kb,
                upload_status=up,
                extraction_status=ext,
                review_status=rev,
                reused=reused,
            )
        )

    for req_doc in scheme.required_documents:
        if req_doc.type != "marksheet":
            matched = by_type.get(req_doc.type, [])
            up, ext, rev, reused = _doc_statuses(matched)
            items.append(
                DetailedDocumentItem(
                    key=req_doc.type,
                    doc_type=req_doc.type,
                    title=req_doc.type.replace("_", " ").title(),
                    reason=req_doc.note or f"Required by {scheme.name.en}",
                    requirement="mandatory" if req_doc.mandatory else "optional",
                    multiple=False,
                    instructions=req_doc.note or f"Upload your {req_doc.type.replace('_', ' ')}.",
                    max_size_mb=settings.doc_max_mb,
                    pack_max_kb=settings.pack_max_kb,
                    upload_status=up,
                    extraction_status=ext,
                    review_status=rev,
                    reused=reused,
                )
            )
            continue

        note = req_doc.note or f"Required by {scheme.name.en}"
        note_low = note.lower()
        scheme_levels = set(scheme.catalogue.education_levels)
        if (
            "10th" in note_low
            or "ssc" in note_low
            or course_level in ("hsc", "iti", "diploma", "ug", "pg")
        ):
            add_marksheet(
                "ssc",
                "10th / SSC Marksheet",
                "Class 10 (SSC)",
                "mandatory" if req_doc.mandatory else "conditional",
                "Upload your 10th SSC marksheet.",
                note,
            )
        if (
            "12th" in note_low
            or "hsc" in note_low
            or scheme.scheme_id == "in_nsp_csss"
            or (course_level in ("ug", "pg") and not has_diploma)
        ):
            add_marksheet(
                "hsc",
                "12th / HSC Marksheet",
                "Class 12 (HSC)",
                "conditional"
                if course_level == "ug"
                else ("mandatory" if req_doc.mandatory else "conditional"),
                "Upload your 12th HSC marksheet.",
                note,
            )
        if has_diploma or "diploma" in scheme_levels:
            add_marksheet(
                "diploma",
                "Diploma Marksheets",
                "Diploma / Polytechnic",
                "mandatory" if course_level == "diploma" else "conditional",
                "Upload all required Diploma semester/year marksheets.",
                note,
                multiple=True,
            )
        if "graduation" in note_low or course_level == "pg" or "pg" in scheme_levels:
            add_marksheet(
                "ug",
                "Graduation Marksheet",
                "Undergraduate Degree",
                "mandatory" if course_level == "pg" else "conditional",
                "Upload your qualifying Graduation marksheet.",
                note,
                multiple=True,
            )
        if isinstance(course_year, int) and course_year > 1:
            add_marksheet(
                "latest",
                "Latest Examination Marksheet",
                f"Current Course (Year {course_year})",
                "mandatory",
                "Upload the latest examination marksheet for your current course.",
                note,
            )
    return items


def _build(db: Session, user_id: int, scheme_id: str, as_of: date | None = None) -> Workspace:
    today = as_of or date.today()
    scheme = _scheme(db, scheme_id)
    results = student_results(db, user_id, today).results
    result = next(r for r in results if r.scheme_id == scheme_id)
    fields = _field_rows(result, scheme)
    blockers: list[str] = []
    if scheme.verification.status != "verified" and not scheme.synthetic:
        blockers.append("rules_not_verified")
    if result.status == "NOT_ELIGIBLE":
        blockers.append("not_eligible")
    if result.missing_fields:
        blockers.append("missing_fields")
    if any(d.mandatory and d.status in DOC_PROBLEMS for d in result.document_checks):
        blockers.append("documents")
    window = _window_blocker(scheme, today)
    if window:
        blockers.append(window)
    record = _record(db, user_id, scheme_id)
    draft_data = dict(record.draft_data or {}) if record else {}
    sections, portal_only = _build_sections(db, user_id, scheme, result, fields, draft_data, today)
    # Review gate (journey v2 Step 8): conflicts resolved, documents of this scheme
    # confirmed, every required form field filled.
    report = user_report(db, user_id, today)
    wanted_docs = {d.type for d in result.document_checks}
    if any(i.severity == "fail" and i.code != "missing_document" for i in report.issues):
        blockers.append("conflicts")
    if any(
        i.code == "not_confirmed" and any(d.doc_type in wanted_docs for d in i.documents)
        for i in report.issues
    ):
        blockers.append("unconfirmed_documents")
    if any(f.required and f.value in (None, "") for s in sections for f in s.fields):
        blockers.append("draft_missing")
    stale = bool(
        record
        and record.approved_snapshot
        and record.approved_snapshot != _snapshot(fields, result.document_checks, sections)
    )
    report = user_report(db, user_id, today)
    profile = complete_profile(report, answers_of(db, user_id))
    detailed_checklist = _detailed_checklist(db, user_id, scheme, profile, report.qualifications)
    return Workspace(
        scheme_id=scheme.scheme_id,
        scheme_version=scheme.version,
        scheme_name=scheme.name,
        department=scheme.department,
        portal=result.portal,
        official_link=scheme.official_link,
        official_link_is_general=result.official_link_is_general,
        guideline_urls=result.guideline_urls,
        verification_status=scheme.verification.status,
        last_verified=scheme.verification.last_verified,
        application_window={
            "start": str(scheme.application_window.start or "") or None,
            "end": str(scheme.application_window.end or "") or None,
        },
        eligibility=result.status,
        fields=fields,
        sections=sections,
        form_maps=map_ids_for(scheme),
        portal_only=portal_only,
        draft_data=draft_data,
        missing_fields=result.missing_fields,
        documents=result.document_checks,
        detailed_checklist=detailed_checklist,
        qualifications=report.qualifications,
        manual_checks=[u.text for u in scheme.unmapped_conditions],
        blockers=blockers,
        can_approve=not blockers,
        preparation_status=_preparation_status(record, not blockers, stale, blockers),
        stage=record.stage if record else "not_started",
        approved_at=record.approved_at.isoformat() if record and record.approved_at else None,
        approval_stale=stale,
        fill_ready=bool(record and record.stage in ("approved", "handed_off") and not stale),
        handed_off_at=(
            record.handed_off_at.isoformat() if record and record.handed_off_at else None
        ),
        official_reference=record.official_reference if record else None,
        government_status=record.government_status if record else "not_reported",
        government_status_note=record.government_status_note if record else None,
        government_status_at=(
            record.government_status_at.isoformat()
            if record and record.government_status_at
            else None
        ),
        history=list(record.history or []) if record else [],
    )


def workspace(db: Session, user_id: int, scheme_id: str, as_of: date | None = None) -> Workspace:
    return _build(db, user_id, scheme_id, as_of)


def _log(record: ApplicationRecord, event: str, detail: str | None = None) -> None:
    record.history = [
        *(record.history or []),
        {"at": utcnow().isoformat(), "event": event, "detail": detail},
    ]


def start(db: Session, user_id: int, scheme_id: str) -> ApplicationRecord:
    scheme = _scheme(db, scheme_id)
    record = _record(db, user_id, scheme_id)
    if record is None:
        record = ApplicationRecord(
            user_id=user_id, scheme_id=scheme_id, scheme_version=scheme.version, history=[]
        )
        _log(record, "started")
        db.add(record)
        db.flush()
    return record


def save_draft(
    db: Session, user_id: int, scheme_id: str, draft_fields: dict[str, Any]
) -> ApplicationRecord:
    """Save editable draft fields and sync valid registry fields to ProfileAnswer."""
    registry = load_registry()
    record = start(db, user_id, scheme_id)
    merged = dict(record.draft_data or {})
    report = user_report(db, user_id, date.today())
    doc_locked = set(report.profile.values)

    for name, value in draft_fields.items():
        if name in APP_ONLY_SPECS:
            problem = check_app_only(name, value)
            if problem:
                raise WorkflowError(problem)
            merged[name] = value.strip() if isinstance(value, str) else value
            continue
        spec = registry.fields.get(name)
        if spec is None or spec.derived_from:
            raise WorkflowError("bad_draft_field")
        if value is not None and value != "" and not spec.accepts(value):
            raise WorkflowError("bad_draft_value")
        if isinstance(value, str) and AADHAAR_LIKE.search(value):
            raise WorkflowError("sensitive_value")
        clean = None if value == "" else value
        merged[name] = clean
        if name not in doc_locked:
            db.execute(
                delete(ProfileAnswer).where(
                    ProfileAnswer.user_id == user_id, ProfileAnswer.field == name
                )
            )
            if clean is not None:
                db.add(ProfileAnswer(user_id=user_id, field=name, value=clean))

    record.draft_data = merged
    _log(record, "draft_saved")
    db.flush()
    return record


def approve(db: Session, user_id: int, scheme_id: str, as_of: date | None = None) -> None:
    """The student explicitly confirms the preview. Only when nothing blocks it."""
    ws = _build(db, user_id, scheme_id, as_of)
    if not ws.can_approve:
        raise WorkflowError("not_ready")
    record = start(db, user_id, scheme_id)
    record.stage = "approved"
    record.scheme_version = ws.scheme_version
    record.approved_at = utcnow()
    record.approved_snapshot = _snapshot(ws.fields, ws.documents, ws.sections)
    _log(record, "approved", f"scheme version {ws.scheme_version}")
    db.flush()


def hand_off(db: Session, user_id: int, scheme_id: str, as_of: date | None = None) -> str:
    """Record that the student is going to the official portal; return its link."""
    ws = _build(db, user_id, scheme_id, as_of)
    record = _record(db, user_id, scheme_id)
    if record is None or record.stage not in ("approved", "handed_off") or ws.approval_stale:
        raise WorkflowError("approve_first")
    if not ws.official_link:
        raise WorkflowError("no_official_link")
    record.stage = "handed_off"
    record.handed_off_at = record.handed_off_at or utcnow()
    _log(record, "handed_off", ws.official_link)
    db.flush()
    return ws.official_link


def set_reference(db: Session, user_id: int, scheme_id: str, reference: str) -> None:
    """The reference number shown by the official portal, typed by the student."""
    record = _record(db, user_id, scheme_id)
    if record is None or record.stage != "handed_off":
        raise WorkflowError("hand_off_first")
    reference = reference.strip()
    if not REFERENCE_PATTERN.match(reference):
        raise WorkflowError("bad_reference")
    record.official_reference = reference
    _log(record, "reference_entered", reference)
    db.flush()


def set_government_status(
    db: Session, user_id: int, scheme_id: str, status: str, note: str | None
) -> None:
    """The status the official portal shows, as reported by the student."""
    record = _record(db, user_id, scheme_id)
    if record is None or record.stage != "handed_off":
        raise WorkflowError("hand_off_first")
    if status not in GOVERNMENT_STATUSES:
        raise WorkflowError("bad_status")
    record.government_status = status
    record.government_status_note = (note or "").strip()[:500] or None
    record.government_status_at = utcnow()
    _log(record, "government_status_reported", status)
    db.flush()


class ApplicationSummary(BaseModel):
    scheme_id: str
    stage: str
    official_reference: str | None
    government_status: str
    updated_at: str


def list_applications(db: Session, user_id: int) -> list[ApplicationSummary]:
    rows = db.scalars(
        select(ApplicationRecord)
        .where(ApplicationRecord.user_id == user_id)
        .order_by(ApplicationRecord.updated_at.desc())
    )
    return [
        ApplicationSummary(
            scheme_id=r.scheme_id,
            stage=r.stage,
            official_reference=r.official_reference,
            government_status=r.government_status,
            updated_at=r.updated_at.isoformat(),
        )
        for r in rows
    ]
