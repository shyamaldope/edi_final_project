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
from app.intake import understand
from app.intake.ai_understand import understand_with_ai
from app.intake.plausibility import Clarification, age_course_clash, check_said
from app.llm.gemini_gate import gemini_gate
from app.models import Document, ProfileAnswer
from app.profile.onboarding import profile_form, stale_answers
from app.profile.validation import AnswerError, check_answers
from app.results.service import answers_of, complete_profile, student_results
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
    # How many schemes the student can still qualify for use this answer (ranking, J2).
    needed_by_count: int = 0
    # Documents that can supply the answer later ("I don't know": where it will come from).
    from_documents: list[str] = []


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
    # Questions the student answered "I don't know / later": not asked again now.
    skipped: list[IntakeQuestion] = []


class ParsedCandidate(BaseModel):
    field: str
    value: Any
    raw_snippet: str
    valid: bool = True
    error_code: str | None = None
    error_params: dict[str, Any] = {}
    conflicts_with_document: dict[str, Any] | None = None
    note: str | None = None  # e.g. "monthly_x12": a monthly income was multiplied by 12


class ParseResponse(BaseModel):
    text: str
    language: str
    candidates: list[ParsedCandidate]
    unmatched: bool = False
    # "deterministic" (offline parser) or "gemini" (J1 gate passed); shown to the student.
    mode: str = "deterministic"
    # Why Gemini was or was not used (gate reason, "ok", "ai_failed"); None = not tried.
    ai_reason: str | None = None
    # Implausible or ambiguous input: ask these first, save nothing until clear.
    clarifications: list[Clarification] = []
    # Understood but no scheme rule uses it (e.g. "farmer"): shown, never saved.
    notes: list[str] = []
    # An age the student said ("I am 19"). Not a field (age comes from the birth date);
    # sent back on confirm so the age/course check still applies.
    stated_age: int | None = None
    # "I don't know" / "later": skip the question.
    dont_know: bool = False


class IntakeValidationError(Exception):
    def __init__(self, errors: list[AnswerError]) -> None:
        super().__init__("invalid_answers")
        self.errors = errors


# The core questions, asked first in this order (they decide which schemes apply).
PRIORITY: dict[str, int] = {
    "course_level": 0,
    "category": 1,
    "annual_family_income": 2,
    "domicile_state": 3,
    "school_class": 4,
    "course_year": 5,
}


def still_possible(db: Session, user_id: int, today: date | None = None) -> set[str]:
    """Ids of published schemes the student can still qualify for."""
    as_of = today or date.today()
    res = student_results(db, user_id, as_of)
    hidden = set(res.not_relevant)
    return {
        r.scheme_id
        for r in res.results
        if r.status != "NOT_ELIGIBLE" and r.scheme_id not in hidden
    }


def intake_plan(
    db: Session, user_id: int, scheme_id: str | None = None, skipped: list[str] | None = None
) -> IntakePlan:
    """Compute only the unanswered, relevant questions + unconfirmed docs + conflicts.

    Order (journey v2, Step 2): scheme-application questions, the core questions, required
    ones, then those a scheme rule uses, optional details last; among equals, the question
    needed by the most schemes the student can still qualify for comes first.
    `skipped` = fields answered "I don't know / later": listed apart, not asked now."""
    registry = load_registry()
    possible = still_possible(db, user_id)
    count: dict[str, int] = {}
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
                needed_count = len(set(f.needed_by) & possible)
                # Dynamic filtering: in discovery mode (no specific scheme selected), do not ask
                # questions that no remaining possible scheme uses (unless explicitly required).
                if scheme_id is None and not f.required and needed_count == 0:
                    continue
                seen.add(f.field)
                weight[f.field] = 0 if f.required else (1 if f.needed_by else 2)
                count[f.field] = needed_count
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
                if af.field in ("name", "aadhaar_last4", "father_name", "caste") or af.locked:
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
    questions.sort(
        key=lambda q: (
            0 if q.reason == "missing_for_scheme" else 1,
            PRIORITY.get(q.field, 50),
            weight.get(q.field, 1),
            -count.get(q.field, 0),
        )
    )
    for q in questions:
        q.needed_by_count = count.get(q.field, 0)
        spec = registry.fields.get(q.field)
        q.from_documents = list(spec.provided_by) if spec and spec.provided_by else []
    skip = set(skipped or [])
    later = [q for q in questions if q.field in skip]
    questions = [q for q in questions if q.field not in skip]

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
        skipped=later,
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


# "I don't know" typed or spoken as an answer: skip the question, never guess a value.
_DONT_KNOW = re.compile(
    r"^\s*(?:i\s*)?(?:don'?t|do not)\s*know|^\s*not\s*sure|^\s*later\b|माहित नाही|माहीत नाही|"
    r"माहिती नाही|पता नहीं|मालूम नहीं|नंतर सांगतो|बाद में",
    re.IGNORECASE,
)


def parse_utterance(
    db: Session,
    user_id: int,
    text: str,
    language: str = "en",
    target_field: str | None = None,
    scheme_id: str | None = None,
    ai_client: Any = None,
) -> ParseResponse:
    """Parse voice/text input into validated, unconfirmed candidate values.

    * Answer to one question (`target_field`): the targeted parser, then the free-form one.
    * Free-form ("Tell us about yourself"): Gemini if the J1 gate allows it, otherwise
      the deterministic parser. Same output either way; `mode` says which was used.
    * Plausibility checks (plausibility.py) may ask a clarifying question: then
      `clarifications` is not empty and the page saves nothing until it is clear.
    """
    registry = load_registry()
    cleaned = text.strip()
    if _DONT_KNOW.search(cleaned):
        return ParseResponse(text=cleaned, language=language, candidates=[], dont_know=True)
    digits = cleaned.translate(understand.DEVANAGARI_DIGITS)
    found: dict[str, Any] = {}
    free = understand.FreeParse()
    mode, ai_reason = "deterministic", None

    if target_field:
        for k, v in _parse_for_target(digits, target_field, registry):
            found[k] = v

    if not found:
        if target_field is None:
            gate = gemini_gate(db, user_id)
            ai_reason = gate.reason
            ai = understand_with_ai(db, cleaned, ai_client) if gate.allowed else None
            if ai is not None:
                free, mode = ai, "gemini"
            elif gate.allowed:
                ai_reason = "ai_failed"
        if mode == "deterministic":
            free = understand.parse_free_text(cleaned)
        found = dict(free.values)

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
                merged.update(found)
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
                note=free.explain.get(field),
            )
        )

    clarifications = check_said(found, values, today, free.stated_age, free.unclear)
    for cand in candidates:
        # Nothing from this sentence is saved until it is clear (spec Step 1). A more
        # specific error (invalid_dob ...) is kept.
        if cand.valid and clarifications:
            cand.valid, cand.error_code = False, "needs_clarification"
    return ParseResponse(
        text=cleaned,
        language=language,
        candidates=candidates,
        unmatched=len(candidates) == 0 and not clarifications,
        mode=mode,
        ai_reason=ai_reason,
        clarifications=clarifications,
        notes=free.notes,
        stated_age=free.stated_age,
    )


def confirm_answers(
    db: Session,
    user_id: int,
    answers: dict[str, Any],
    scheme_id: str | None = None,
    stated_age: int | None = None,
    skipped: list[str] | None = None,
) -> dict[str, Any]:
    """Explicit student confirmation: persist to ProfileAnswer + optional scheme draft.

    `stated_age` = an age the student said in the same sentence ("I am 13"): the
    age/course plausibility check also uses it, so "13 years old, third-year BTech" can
    never be saved, whichever page sends it."""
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
        clash = age_course_clash(values, today, stated_age) if stated_age is not None else None
        if clash is not None and not any(e.code == "age_course_mismatch" for e in errors):
            errors.append(AnswerError(field=clash.ask, code=clash.code, params=clash.params))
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

    plan = intake_plan(db, user_id, scheme_id, skipped=skipped)
    saved = sorted(set(registry_body) | set(draft_body))
    return {
        "saved_fields": saved,
        "skipped_locked_fields": skipped_locked,
        "plan": plan.model_dump(),
        "workspace": ws.model_dump() if ws else None,
    }
