"""Conversational intake & reconciliation service.

Reuses:
  * `profile_form`, `stale_answers`, `is_visible` (app.profile.onboarding)
  * `check_answers` (app.profile.validation)
  * `user_report` (app.consistency.service)
  * `complete_profile`, `answers_of` (app.results.service)
  * `workspace`, `save_draft`, `APP_ONLY_SPECS` (app.applications.service)

Never stores unconfirmed AI values, never overrides confirmed document values,
and never automates external portal submission.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.applications import service as app_service
from app.consistency.service import user_report
from app.models import Document, ProfileAnswer
from app.profile.onboarding import profile_form, stale_answers
from app.profile.validation import AnswerError, check_answers
from app.results.service import answers_of, complete_profile
from app.rules.registry import FieldRegistry, load_registry


class IntakeQuestion(BaseModel):
    field: str
    type: str
    values: list[str] | None = None
    unit: str | None = None
    min: float | None = None
    max: float | None = None
    required: bool = False
    section: str  # "profile" | "application"
    reason: str  # "missing_for_profile" | "missing_for_scheme"


class UnconfirmedDocSummary(BaseModel):
    document_id: int
    doc_type: str | None = None
    filename: str | None = None
    fields: dict[str, Any] = {}


class IntakeConflict(BaseModel):
    field: str
    code: str
    detail: dict[str, Any] | str = ""


class IntakePlan(BaseModel):
    scheme_id: str | None = None
    scheme_name: dict[str, str | None] | None = None
    portal: str | None = None
    next_questions: list[IntakeQuestion]
    answered_count: int
    total_needed: int
    unconfirmed_documents: list[UnconfirmedDocSummary]
    conflicts: list[IntakeConflict]
    ready_for_draft: bool


class ParsedCandidate(BaseModel):
    field: str
    value: Any
    raw_snippet: str
    valid: bool = True
    error_code: str | None = None
    error_params: dict[str, Any] = {}
    conflicts_with_document: dict[str, Any] | None = None


class ParseResponse(BaseModel):
    text: str
    language: str
    candidates: list[ParsedCandidate]
    unmatched: bool = False


class IntakeValidationError(Exception):
    def __init__(self, errors: list[AnswerError]) -> None:
        super().__init__("invalid_answers")
        self.errors = errors


def intake_plan(db: Session, user_id: int, scheme_id: str | None = None) -> IntakePlan:
    """Compute only the unanswered, relevant questions + unconfirmed docs + conflicts."""
    form = profile_form(db, user_id)
    questions: list[IntakeQuestion] = []
    seen: set[str] = set()
    # 0 = must be answered, 1 = a scheme rule uses it, 2 = optional detail (school name ...)
    weight: dict[str, int] = {}
    answered_count = 0
    total_needed = 0

    for sec in form.sections:
        for f in sec.fields:
            total_needed += 1
            if f.value is not None:
                answered_count += 1
            elif not f.locked and f.field not in seen:
                seen.add(f.field)
                weight[f.field] = 0 if f.required else (1 if f.needed_by else 2)
                questions.append(
                    IntakeQuestion(
                        field=f.field,
                        type=f.type,
                        values=f.values,
                        unit=f.unit,
                        min=f.min,
                        max=f.max,
                        required=f.required,
                        section="profile",
                        reason="missing_for_profile",
                    )
                )

    ws: app_service.Workspace | None = None
    if scheme_id:
        ws = app_service.workspace(db, user_id, scheme_id)
        for sec_app in ws.sections:
            for af in sec_app.fields:
                if af.field in ("name", "aadhaar_last4", "father_name", "caste"):
                    continue
                if af.value is None and not af.locked and af.field not in seen:
                    seen.add(af.field)
                    questions.append(
                        IntakeQuestion(
                            field=af.field,
                            type=af.type,
                            values=af.values,
                            unit=af.unit,
                            required=af.required,
                            section="application",
                            reason="missing_for_scheme",
                        )
                    )
                    total_needed += 1

    # Order: scheme-application questions, then the core questions below, then required
    # ones, then those a scheme rule uses; optional details last. Otherwise form order.
    priority = {
        "course_level": 0,
        "category": 1,
        "annual_family_income": 2,
        "domicile_state": 3,
        "school_class": 4,
        "course_year": 5,
    }
    questions.sort(
        key=lambda q: (
            0 if q.reason == "missing_for_scheme" else 1,
            priority.get(q.field, 50),
            weight.get(q.field, 1),
        )
    )

    unconfirmed_docs: list[UnconfirmedDocSummary] = []
    docs = db.scalars(
        select(Document).where(
            Document.user_id == user_id,
            Document.status == "ready",
            Document.confirmed.is_(False),
        )
    ).all()
    for d in docs:
        unconfirmed_docs.append(
            UnconfirmedDocSummary(
                document_id=d.id,
                doc_type=d.doc_type,
                filename=d.filename,
                fields={ef.name: ef.value for ef in d.fields if ef.value is not None},
            )
        )

    report = user_report(db, user_id, date.today())
    conflicts = [
        IntakeConflict(
            field=issue.field or issue.code,
            code=issue.code,
            detail=issue.detail,
        )
        for issue in report.issues
    ]

    ready_for_draft = bool(ws.can_approve) if ws is not None else (len(questions) == 0)
    return IntakePlan(
        scheme_id=ws.scheme_id if ws else None,
        scheme_name=ws.scheme_name.model_dump() if ws else None,
        portal=ws.portal if ws else None,
        next_questions=questions,
        answered_count=answered_count,
        total_needed=total_needed,
        unconfirmed_documents=unconfirmed_docs,
        conflicts=conflicts,
        ready_for_draft=ready_for_draft,
    )


_YES_WORDS = {
    "yes",
    "true",
    "yeah",
    "yep",
    "haan",
    "han",
    "ha",
    "ho",
    "hoy",
    "हाँ",
    "हां",
    "होय",
    "हो",
}
_NO_WORDS = {"no", "false", "nope", "nahi", "nahin", "na", "नहीं", "नही", "नाही", "ना"}

_L = r"(?:^|(?<=[\s,.;!?।()]))"
_R = r"(?=$|[\s,.;!?।()])"

_COURSE_LEVEL_MAP = [
    (
        _L
        + r"(class\s*[1-8]|std\s*[1-8]|pre[\s-]*matric|इयत्ता\s*[1-8]|कक्षा\s*[1-8]|पांचवीं|पाँचवीं)"
        + _R,
        "pre_matric",
    ),
    (_L + r"(class\s*(9|10)|10th|ssc|matric|दहावी|10वी|दसवीं|कक्षा\s*(9|10))" + _R, "ssc"),
    (
        _L
        + r"(class\s*(11|12)|11th|12th|hsc|junior\s*college|बारावी|12वी|अकरावी|11वी|बारहवीं|ग्यारहवीं)"
        + _R,
        "hsc",
    ),
    (_L + r"(iti)" + _R, "iti"),
    (_L + r"(diploma|polytechnic|डिप्लोमा)" + _R, "diploma"),
    (
        _L
        + r"(b\.?e\.?|b\.?tech|b\.?sc|b\.?com|b\.?a\.?|undergraduate|ug|graduation|"
        + r"engineering|अभियांत्रिकी|पदवी|स्नातक|इंजीनियरिंग|बी\.?ई\.?|बी\.?टेक)"
        + _R,
        "ug",
    ),
    (
        _L
        + r"(m\.?e\.?|m\.?tech|m\.?sc|m\.?com|m\.?a\.?|mba|postgraduate|pg|master|"
        + r"पदव्युत्तर|स्नातकोत्तर|एम\.?टेक|एम\.?ई\.?)"
        + _R,
        "pg",
    ),
    (_L + r"(phd|ph\.d|doctorate|पीएचडी)" + _R, "phd"),
]

_CATEGORY_MAP = [
    (_L + r"(vjnt|vj|nt[\s\-\(\)]*[a-d]?)" + _R, "VJNT"),
    (_L + r"(obc|other\s*backward|इ\.मा\.व\.|ओबीसी)" + _R, "OBC"),
    (_L + r"(sebc|maratha)" + _R, "SEBC"),
    (_L + r"(sbc)" + _R, "SBC"),
    (_L + r"(ews|economically\s*weaker)" + _R, "EWS"),
    (_L + r"(sc|scheduled\s*caste|अनुसूचित\s*जाती|अनुसूचित\s*जाति)" + _R, "SC"),
    (_L + r"(st|scheduled\s*tribe|अनुसूचित\s*जमाती|अनुसूचित\s*जनजाति)" + _R, "ST"),
    (_L + r"(nb|neo[\s-]*buddhist|नवबौद्ध)" + _R, "NB"),
    (_L + r"(open|general|unreserved|खुला|सामान्य)" + _R, "OPEN"),
]

_GENDER_MAP = [
    (_L + r"(female|girl|woman|महिला|मुलगी|स्त्री|लड़की|औरत)" + _R, "female"),
    (_L + r"(male|boy|man|पुरुष|मुलगा|लड़का|आदमी)" + _R, "male"),
    (_L + r"(transgender|तृतीयपंथी)" + _R, "transgender"),
]


def _extract_income(low: str) -> int | None:
    lakh_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|लाख)" + _R, low)
    if lakh_m:
        return int(round(float(lakh_m.group(1)) * 100000))
    thou_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:k|thousand|हजार)" + _R, low)
    if thou_m:
        return int(round(float(thou_m.group(1)) * 1000))
    num_m = re.search(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]{3,8})", low)
    if num_m:
        return int(num_m.group(1).replace(",", ""))
    return None


def _extract_date(text: str) -> str | None:
    iso_m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso_m:
        return iso_m.group(1)
    dmy_m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", text)
    if dmy_m:
        dd, mm, yyyy = int(dmy_m.group(1)), int(dmy_m.group(2)), int(dmy_m.group(3))
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            return f"{yyyy:04d}-{mm:02d}-{dd:02d}"
    return None


def _parse_for_target(
    text: str, target_field: str, registry: FieldRegistry
) -> list[tuple[str, Any]]:
    cleaned = text.strip()
    low = cleaned.lower()
    spec = registry.get(target_field)
    app_spec = app_service.APP_ONLY_SPECS.get(target_field, {})
    ftype = spec.type if spec else app_spec.get("type", "string")

    if target_field == "annual_family_income":
        inc = _extract_income(low)
        if inc is not None:
            return [(target_field, inc)]

    if target_field == "domicile_state":
        if any(w in low for w in ("maharashtra", "mh", "महाराष्ट्र")):
            return [("domicile_state", "MH")]
        if any(w in low for w in ("other", "outside", "इतर", "अन्य")):
            return [("domicile_state", "OTHER")]

    if target_field == "admission_type":
        if "cap" in low or "centralised" in low or "cet" in low:
            return [("admission_type", "cap")]
        if "management" in low:
            return [("admission_type", "management")]
        if "institute" in low:
            return [("admission_type", "institute_level")]

    if target_field == "institution_type":
        # Checked in this order: "unaided" / "विनाअनुदानित" contain "aided" / "अनुदानित".
        words = [
            ("unaided", ("unaided", "non-aided", "विनाअनुदानित", "विना अनुदानित", "गैर-अनुदानित")),
            ("aided", ("aided", "अनुदानित", "सहायता प्राप्त")),
            ("government", ("government", "govt", "शासकीय", "सरकारी")),
            ("private", ("private", "खाजगी", "खासगी", "निजी")),
        ]
        for opt, names in words:
            if any(n in low for n in names):
                return [("institution_type", opt)]

    if target_field == "course_mode":
        words = [
            ("part_time", ("part time", "part-time", "अर्धवेळ", "अंशकालिक")),
            ("distance", ("distance", "correspondence", "दूरस्थ", "पत्राचार")),
            ("virtual", ("online", "virtual", "ऑनलाइन", "ऑनलाईन")),
            ("regular", ("regular", "full time", "नियमित", "पूर्णवेळ")),
        ]
        for opt, names in words:
            if any(n in low for n in names):
                return [("course_mode", opt)]

    if target_field == "grade_system":
        if any(w in low for w in ("cgpa", "sgpa", "grade", "ग्रेड")):
            return [("grade_system", "cgpa")]
        if any(w in low for w in ("percent", "%", "टक्के", "प्रतिशत")):
            return [("grade_system", "percentage")]

    if ftype == "boolean":
        tokens = set(re.findall(r"[^\s,.;!?]+", low))
        if tokens & _YES_WORDS:
            return [(target_field, True)]
        if tokens & _NO_WORDS:
            return [(target_field, False)]

    if ftype == "date":
        d = _extract_date(cleaned)
        if d:
            return [(target_field, d)]

    if ftype == "integer":
        m = re.search(r"-?\d+", cleaned)
        if m:
            return [(target_field, int(m.group(0)))]

    if ftype == "number":
        m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if m:
            return [(target_field, float(m.group(0)))]

    if ftype == "enum" and spec and spec.values:
        # Whole words only: "first year" must not match the category "ST".
        for v in spec.values:
            word = re.escape(str(v).lower()).replace("_", "[ _-]?")
            if re.search(_L + word + _R, low):
                return [(target_field, v)]

    if ftype == "string" and cleaned:
        return [(target_field, cleaned)]

    return []


def parse_utterance(
    db: Session,
    user_id: int,
    text: str,
    language: str = "en",
    target_field: str | None = None,
    scheme_id: str | None = None,
) -> ParseResponse:
    """Parse voice/text input into validated, unconfirmed candidate values."""
    registry = load_registry()
    cleaned = text.strip()
    low = cleaned.lower()
    found: dict[str, Any] = {}

    if target_field:
        for k, v in _parse_for_target(cleaned, target_field, registry):
            found[k] = v

    # Also scan multi-field phrases if nothing matched target_field or free-form chat was used.
    if not found:
        for pat, val in _COURSE_LEVEL_MAP:
            if re.search(pat, low):
                found.setdefault("course_level", val)
                break
        cls_m = re.search(r"\b(?:class|std|इयत्ता|कक्षा)\s*(\d{1,2})\b", low)
        if cls_m:
            found.setdefault("school_class", int(cls_m.group(1)))
        for pat, val in _CATEGORY_MAP:
            if re.search(pat, low):
                found.setdefault("category", val)
                break
        for pat, val in _GENDER_MAP:
            if re.search(pat, low):
                found.setdefault("gender", val)
                break
        if "income" in low or "उत्पन्न" in low or "आय" in low or "lakh" in low or "लाख" in low:
            inc = _extract_income(low)
            if inc is not None:
                found.setdefault("annual_family_income", inc)
        pct_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|percentage|टक्के|प्रतिशत)", low)
        if pct_m:
            found.setdefault("previous_marks_percentage", float(pct_m.group(1)))
        ay_m = re.search(r"\b(20\d{2}-\d{2,4})\b", cleaned)
        if ay_m:
            found.setdefault("academic_year", ay_m.group(1))

    today = date.today()
    current = complete_profile(user_report(db, user_id, today), answers_of(db, user_id))
    values = {n: pv.value for n, pv in current.values.items()}

    candidates: list[ParsedCandidate] = []
    for field, val in found.items():
        spec = registry.get(field)
        err_code: str | None = None
        err_params: dict[str, Any] = {}
        valid = True

        if spec is not None:
            checked: Any = val
            if spec.type == "date" and isinstance(val, str):
                try:
                    checked = date.fromisoformat(val)
                except ValueError:
                    checked = val
            if not spec.accepts(checked):
                valid, err_code = False, "bad_value"
            else:
                merged = dict(values)
                merged[field] = val
                errs = check_answers({field: val}, merged, registry, today, section=None)
                if errs:
                    valid, err_code, err_params = False, errs[0].code, errs[0].params
        elif field not in app_service.APP_ONLY_SPECS:
            valid, err_code = False, "unknown_field"

        conflict_doc: dict[str, Any] | None = None
        existing = current.get(field)
        if (
            existing is not None
            and existing.source.method != "typed"
            and str(existing.value) != str(val)
        ):
            conflict_doc = {
                "document_type": existing.source.document_type,
                "document_value": existing.value,
            }

        candidates.append(
            ParsedCandidate(
                field=field,
                value=val,
                raw_snippet=cleaned,
                valid=valid,
                error_code=err_code,
                error_params=err_params,
                conflicts_with_document=conflict_doc,
            )
        )

    return ParseResponse(
        text=cleaned,
        language=language,
        candidates=candidates,
        unmatched=len(candidates) == 0,
    )


def confirm_answers(
    db: Session,
    user_id: int,
    answers: dict[str, Any],
    scheme_id: str | None = None,
) -> dict[str, Any]:
    """Explicit student confirmation: persist to ProfileAnswer + optional scheme draft."""
    registry = load_registry()
    today = date.today()
    current = complete_profile(user_report(db, user_id, today), answers_of(db, user_id))

    registry_body: dict[str, Any] = {}
    draft_body: dict[str, Any] = {}
    skipped_locked: list[str] = []

    for field, raw_val in answers.items():
        existing = current.get(field)
        if existing is not None and existing.source.method != "typed":
            skipped_locked.append(field)
            continue
        spec = registry.get(field)
        if spec is not None and not spec.derived_from:
            val = raw_val.strip() if isinstance(raw_val, str) and spec.type == "string" else raw_val
            checked = val
            if val is not None and spec.type == "date" and isinstance(val, str):
                try:
                    checked = date.fromisoformat(val)
                except ValueError:
                    checked = val
            if val is not None and not spec.accepts(checked):
                raise IntakeValidationError([AnswerError(field=field, code="bad_value")])
            registry_body[field] = val
            if scheme_id and (
                field in app_service.FIELD_SECTION or field in app_service.APP_ONLY_SPECS
            ):
                draft_body[field] = val
        elif field in app_service.APP_ONLY_SPECS:
            draft_body[field] = raw_val.strip() if isinstance(raw_val, str) else raw_val
        else:
            raise IntakeValidationError([AnswerError(field=field, code="unknown_field")])

    if registry_body:
        values = {n: pv.value for n, pv in current.values.items()}
        for n, v in registry_body.items():
            values[n] = v
        values = {n: v for n, v in values.items() if v is not None}
        errors = check_answers(registry_body, values, registry, today, section=None)
        if errors:
            raise IntakeValidationError(errors)

        for n, v in registry_body.items():
            db.execute(
                delete(ProfileAnswer).where(
                    ProfileAnswer.user_id == user_id, ProfileAnswer.field == n
                )
            )
            if v is not None:
                db.add(ProfileAnswer(user_id=user_id, field=n, value=v))
        db.flush()

        existing_typed = answers_of(db, user_id)
        stale = stale_answers(list(existing_typed), values)
        if stale:
            db.execute(
                delete(ProfileAnswer).where(
                    ProfileAnswer.user_id == user_id, ProfileAnswer.field.in_(stale)
                )
            )
        db.commit()

    ws: app_service.Workspace | None = None
    if scheme_id:
        if draft_body:
            app_service.save_draft(db, user_id, scheme_id, draft_body)
        ws = app_service.workspace(db, user_id, scheme_id)

    plan = intake_plan(db, user_id, scheme_id)
    saved = sorted(set(registry_body) | set(draft_body))
    return {
        "saved_fields": saved,
        "skipped_locked_fields": skipped_locked,
        "plan": plan.model_dump(),
        "workspace": ws.model_dump() if ws else None,
    }
