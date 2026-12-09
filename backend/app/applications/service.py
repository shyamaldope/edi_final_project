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

from app.consistency.service import user_report
from app.models import ApplicationRecord, ProfileAnswer, User
from app.models.application import GOVERNMENT_STATUSES
from app.models.base import utcnow
from app.results.service import DISCLAIMER, answers_of, complete_profile, student_results
from app.rules.dsl import LocalizedText, SchemeDSL, iter_conditions
from app.rules.engine import DocumentCheck, EligibilityStatus, SchemeResult
from app.rules.registry import load_registry
from app.schemes.versioning import published_schemes

REFERENCE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/._-]{2,59}$")
DOC_PROBLEMS = ("missing", "invalid", "not_provided")

# Application-only fields (not eligibility rules) needed when filling official portal forms.
APP_ONLY_SPECS: dict[str, dict[str, Any]] = {
    "institution_name": {"type": "string", "section": "academic"},
    "bank_aadhaar_seeded": {"type": "boolean", "section": "portal_readiness"},
    "otr_number": {"type": "string", "section": "portal_readiness"},
    "mahadbt_username_ready": {"type": "boolean", "section": "portal_readiness"},
}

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
    field: str
    type: str = "string"
    values: list[str] | None = None
    unit: str | None = None
    value: Any = None
    source: str | None = None  # document | typed | derived | draft | account
    document_type: str | None = None
    locked: bool = False
    required: bool = False
    rule_result: str | None = None


class ApplicationSection(BaseModel):
    key: str
    fields: list[ApplicationField]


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
    draft_data: dict[str, Any] = {}
    missing_fields: list[str]
    documents: list[DocumentCheck]
    manual_checks: list[str]  # clauses the student must confirm on the official page
    blockers: list[str]  # why approval is not possible yet
    can_approve: bool
    preparation_status: str = "not_started"
    # local progress (this app) vs. status on the official portal (student-reported)
    stage: str
    approved_at: str | None
    approval_stale: bool  # the details changed after approval: approve again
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


def _snapshot(fields: list[FieldRow], documents: list[DocumentCheck]) -> dict[str, Any]:
    return {
        "fields": {f.field: f.value for f in fields},
        "documents": {d.type: d.document_id for d in documents},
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


def _build_sections(
    db: Session,
    user_id: int,
    scheme: SchemeDSL,
    result: SchemeResult,
    fields: list[FieldRow],
    draft_data: dict[str, Any],
    today: date,
) -> list[ApplicationSection]:
    registry = load_registry()
    report = user_report(db, user_id, today)
    answers = answers_of(db, user_id)
    profile = complete_profile(report, answers)
    user = db.get(User, user_id)
    rule_outcomes = {f.field: f.rule_result for f in fields}
    needed = set(result.missing_fields)
    rule_fields = {c.field for c in iter_conditions(scheme.criteria)}

    # Always include core personal identity + academic + scheme-relevant fields.
    wanted: list[str] = ["name", "date_of_birth", "gender", "domicile_state", "district"]
    for f in sorted(rule_fields | needed):
        if f not in wanted:
            wanted.append(f)
    for f in ("course_level", "course_stream", "degree_name", "institution_name"):
        if f not in wanted:
            wanted.append(f)
    portal = scheme.catalogue.portal if scheme.catalogue else None
    wanted.append("bank_aadhaar_seeded")
    if portal == "NSP":
        wanted.append("otr_number")
    elif portal == "MahaDBT":
        wanted.append("mahadbt_username_ready")

    grouped: dict[str, list[ApplicationField]] = {
        "personal": [],
        "category_income": [],
        "academic": [],
        "family_special": [],
        "portal_readiness": [],
    }
    for name in wanted:
        spec = registry.fields.get(name)
        app_spec = APP_ONLY_SPECS.get(name)
        if spec is None and app_spec is None:
            continue
        section_key = str(app_spec["section"] if app_spec else FIELD_SECTION.get(name, "academic"))
        pv = profile.values.get(name)
        val: Any = None
        src: str | None = None
        doc_type: str | None = None
        locked = False
        if pv is not None:
            val = pv.value
            doc_type = pv.source.document_type
            if pv.source.method == "typed":
                src = "typed"
            elif pv.source.method == "derived":
                src = "derived"
                locked = True
            else:
                src = "document"
                locked = True
        elif name in draft_data and draft_data[name] is not None:
            val = draft_data[name]
            src = "draft"
        elif name == "name" and user and user.full_name:
            val = user.full_name
            src = "account"

        grouped.setdefault(section_key, []).append(
            ApplicationField(
                field=name,
                type=str(app_spec["type"]) if app_spec else spec.type,  # type: ignore[union-attr]
                values=[str(v) for v in spec.values] if (spec and spec.values) else None,
                unit=spec.unit if spec else None,
                value=val,
                source=src,
                document_type=doc_type,
                locked=locked,
                required=name in needed or name in ("name", "bank_aadhaar_seeded"),
                rule_result=rule_outcomes.get(name),
            )
        )
    return [ApplicationSection(key=k, fields=v) for k, v in grouped.items() if v]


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
    sections = _build_sections(db, user_id, scheme, result, fields, draft_data, today)
    stale = bool(
        record
        and record.approved_snapshot
        and record.approved_snapshot != _snapshot(fields, result.document_checks)
    )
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
        draft_data=draft_data,
        missing_fields=result.missing_fields,
        documents=result.document_checks,
        manual_checks=[u.text for u in scheme.unmapped_conditions],
        blockers=blockers,
        can_approve=not blockers,
        preparation_status=_preparation_status(record, not blockers, stale, blockers),
        stage=record.stage if record else "not_started",
        approved_at=record.approved_at.isoformat() if record and record.approved_at else None,
        approval_stale=stale,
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
            merged[name] = value
            continue
        spec = registry.fields.get(name)
        if spec is None or spec.derived_from:
            raise WorkflowError("bad_draft_field")
        if value is not None and value != "" and not spec.accepts(value):
            raise WorkflowError("bad_draft_value")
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
    record.approved_snapshot = _snapshot(ws.fields, ws.documents)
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
