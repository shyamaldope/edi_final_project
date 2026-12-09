"""Guided, progressive profile form (master prompt: onboarding + family profile).

Only fields that a PUBLISHED scheme rule actually uses are asked, grouped into short
sections. A question appears only when it is relevant (`SHOW_IF`), e.g. the SSC
percentage only after "passed SSC = yes". Values read from a verified document are
shown as locked (documents always win over typed answers, SPEC F6); everything else
is a typed answer with LOW trust, saved through PUT /api/profile/answers.
"""

from datetime import date
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.consistency.service import user_report
from app.models import ProfileAnswer
from app.profile.relevance import relevant_schemes
from app.results.service import answers_of, complete_profile
from app.rules.dsl import SchemeDSL, iter_conditions
from app.rules.registry import load_registry
from app.schemes.versioning import published_schemes

# Section -> fields, in the order a student would naturally answer them. Education comes
# first: the education level decides which schemes (and so which questions) apply.
SECTIONS: dict[str, list[str]] = {
    "education": [
        "course_level",
        "institution_name",
        "academic_year",
        # School (classes 1-10)
        "school_class",
        "school_board",
        # Course details (junior college, ITI/diploma, degree, PG)
        "course_stream",
        "degree_name",
        "pg_course",
        "branch",
        "university",
        "course_year",
        "current_semester",
        # Results
        "grade_system",
        "cgpa_scale",
        "latest_sgpa",
        "latest_cgpa",
        "previous_marks_percentage",
        "last_exam_passing_year",
        "passed_ssc",
        "ssc_percentage",
        "passed_hsc",
        "hsc_percentage",
        "previous_degree",
        "graduation_percentage",
    ],
    "basics": [
        "gender",
        "date_of_birth",
        "domicile_state",
        "karnataka_border_resident",
        "district",
        "marital_status",
    ],
    "category": [
        "category",
        "has_caste_validity",
        "minority_community",
        "has_disability",
        "disability_percentage",
    ],
    "family": [
        "annual_family_income",
        "among_first_two_children",
        "parent_ex_serviceman",
        "parent_freedom_fighter",
        "parent_listed_worker",
        "ward_of_rpf_rpsf",
        "swanath_hardship_category",
    ],
    "course": [
        "course_mode",
        "is_professional_course",
        "institution_type",
        "institution_in_maharashtra",
        "institution_recognised",
        "admission_type",
        "admission_category",
        "failures_in_course",
        "gap_years",
        "is_hosteller",
    ],
    "other": [
        "availing_other_scholarship",
        "goi_post_matric_scholarship_holder",
        "in_full_time_employment",
        "dmer_2019_affected_list",
        "ssc_from_govt_vidyaniketan",
    ],
}

# Education stages, built from the registry's `course_level` values.
SCHOOL = ["pre_matric", "ssc"]
JUNIOR_COLLEGE = ["hsc"]
VOCATIONAL = ["iti", "diploma"]
UG = ["ug"]
PG = ["pg", "phd"]
POST_MATRIC = JUNIOR_COLLEGE + VOCATIONAL + UG + PG

# Academic details no scheme rule uses: always asked (when the stage fits), because they
# tailor the form and the document checklist (which marksheet, which year).
ACADEMIC_DETAILS = {
    "institution_name",
    "academic_year",
    "school_class",
    "school_board",
    "course_year",
    "degree_name",
    "pg_course",
    "branch",
    "university",
    "current_semester",
    "grade_system",
    "cgpa_scale",
    "latest_sgpa",
    "latest_cgpa",
    "previous_degree",
    "last_exam_passing_year",
}

# field -> the course levels at which the question makes sense. A Class 5 student
# (pre_matric) never sees engineering, semester or CGPA questions.
SHOW_FOR_LEVEL: dict[str, list[str]] = {
    "institution_name": SCHOOL + POST_MATRIC,
    "academic_year": SCHOOL + POST_MATRIC,
    "school_class": SCHOOL,
    "school_board": SCHOOL + JUNIOR_COLLEGE,
    "course_stream": POST_MATRIC,
    "degree_name": VOCATIONAL + UG,
    "pg_course": PG,
    "branch": VOCATIONAL + UG + PG,
    "university": UG + PG,
    "course_year": POST_MATRIC,
    "current_semester": VOCATIONAL + UG + PG,
    "grade_system": VOCATIONAL + UG + PG,
    "cgpa_scale": VOCATIONAL + UG + PG,
    "latest_sgpa": VOCATIONAL + UG + PG,
    "latest_cgpa": VOCATIONAL + UG + PG,
    "previous_marks_percentage": SCHOOL + POST_MATRIC,
    "last_exam_passing_year": POST_MATRIC,
    # Students in 11th/12th, a diploma, degree, PG or PhD have passed SSC: it is implied
    # (results.service.AFTER_SSC_LEVELS), so only ITI students are asked.
    "passed_ssc": ["iti"],
    "passed_hsc": UG + PG,
    "hsc_percentage": UG + PG,
    "previous_degree": PG,
    "graduation_percentage": PG,
    **{name: POST_MATRIC for name in SECTIONS["course"]},
    # Also asked at school when a relevant school scheme uses them (e.g. a government /
    # aided school, regular student).
    "course_mode": SCHOOL + POST_MATRIC,
    "institution_type": SCHOOL + POST_MATRIC,
}
# field -> (other field, values that make the question relevant)
SHOW_IF: dict[str, tuple[str, list[Any]]] = {
    "ssc_percentage": ("passed_ssc", [True]),
    "karnataka_border_resident": ("domicile_state", ["OTHER"]),
    "hsc_percentage": ("passed_hsc", [True]),
    "disability_percentage": ("has_disability", [True]),
    "cgpa_scale": ("grade_system", ["cgpa"]),
    "latest_sgpa": ("grade_system", ["cgpa"]),
    "latest_cgpa": ("grade_system", ["cgpa"]),
}
# Yes/no questions asked only so that a follow-up question can be skipped. A gate is shown
# only when its follow-up is needed by a scheme relevant to the student.
GATES: dict[str, str] = {"has_disability": "disability_percentage", "passed_hsc": "hsc_percentage"}
# Junior college students choose only school streams; the course year is 11th / 12th.
STREAMS_FOR_LEVEL: dict[str, list[str]] = {
    "hsc": ["arts", "commerce", "science", "vocational", "other"],
}
# Course years that exist at each level (the registry allows 1-6 overall).
YEARS_FOR_LEVEL: dict[str, int] = {"hsc": 2, "iti": 2, "diploma": 3, "ug": 5, "pg": 3, "phd": 6}
SCHOOL_CLASSES: dict[str, tuple[int, int]] = {"pre_matric": (1, 8), "ssc": (9, 10)}
# Conditionally required: when `trigger` has one of `values`, `field` must be answered
# (a value from a confirmed document counts as an answer).
REQUIRED_IF: list[tuple[str, list[Any], str]] = [
    ("course_level", SCHOOL, "school_class"),
    ("course_level", POST_MATRIC, "course_year"),
    ("course_level", VOCATIONAL + UG, "degree_name"),
    ("course_level", PG, "pg_course"),
    ("passed_hsc", [True], "hsc_percentage"),
    ("has_disability", [True], "disability_percentage"),
    ("grade_system", ["cgpa"], "cgpa_scale"),
    ("grade_system", ["cgpa"], "latest_cgpa"),
]


def is_visible(name: str, values: dict[str, Any]) -> bool:
    """Is the question relevant for this student, given the answers so far?"""
    levels = SHOW_FOR_LEVEL.get(name)
    if levels is not None and values.get("course_level") not in levels:
        return False
    rule = SHOW_IF.get(name)
    return not (rule and values.get(rule[0]) not in rule[1])


def stale_answers(names: list[str], values: dict[str, Any]) -> list[str]:
    """Typed answers that no longer fit the student (e.g. "engineering" stream after the
    level was changed to school). Removed on save so they cannot reach the rule engine.
    Only decided when the deciding answer is known."""
    stale = []
    for name in names:
        levels = SHOW_FOR_LEVEL.get(name)
        level = values.get("course_level")
        if levels is not None and level is not None and level not in levels:
            stale.append(name)
            continue
        rule = SHOW_IF.get(name)
        if rule and values.get(rule[0]) is not None and values[rule[0]] not in rule[1]:
            stale.append(name)
    return stale


def options_for(name: str, values: dict[str, Any]) -> list[str] | None:
    """Choices narrowed to the student's level (None = the registry's own list)."""
    level = values.get("course_level")
    if name == "course_stream" and level in STREAMS_FOR_LEVEL:
        return STREAMS_FOR_LEVEL[level]
    if name == "course_year" and level in YEARS_FOR_LEVEL:
        return [str(y) for y in range(1, YEARS_FOR_LEVEL[level] + 1)]
    if name == "school_class" and level in SCHOOL_CLASSES:
        low, high = SCHOOL_CLASSES[level]
        return [str(c) for c in range(low, high + 1)]
    if name == "cgpa_scale":
        return ["10", "7", "4"]
    return None


def _as_form_text(value: Any) -> str:
    """A value as the form's <select> sends it (booleans as "true" / "false")."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def required_fields(values: dict[str, Any]) -> set[str]:
    return {f for trigger, when, f in REQUIRED_IF if values.get(trigger) in when}


class FormField(BaseModel):
    field: str
    type: str
    values: list[str] | None
    unit: str | None
    value: Any = None
    source: str | None = None  # "document" | "typed" | "derived"
    document_type: str | None = None
    locked: bool = False  # read from a document: change the document, not the answer
    needed_by: list[str]  # scheme_ids whose rules use this field
    min: float | None = None
    max: float | None = None
    required: bool = False
    profile_only: bool = False  # an academic detail no rule uses (tailors the checklist)
    # Shown only while `depends_on` has one of `depends_values` (as the form sends them:
    # "true" / "false" for yes/no). Lets the page hide a follow-up at once when the student
    # changes the answer it depends on (e.g. disability "No" hides the percentage).
    depends_on: str | None = None
    depends_values: list[str] | None = None


class FormSection(BaseModel):
    key: str
    fields: list[FormField]
    answered: int
    total: int


class ProfileForm(BaseModel):
    sections: list[FormSection]
    answered: int
    total: int
    percent: int
    # Course year / semester typed before this academic year began: ask to update them.
    update_year_reminder: bool = False


def _needed_by(schemes: list[SchemeDSL]) -> dict[str, list[str]]:
    """field -> ids of the given schemes whose rules use it. A derived field (age) is
    asked through the field it comes from (date of birth)."""
    registry = load_registry()
    used: dict[str, list[str]] = {}
    for scheme in schemes:
        for cond in iter_conditions(scheme.criteria):
            spec = registry.fields.get(cond.field)
            name = spec.derived_from if spec and spec.derived_from else cond.field
            ids = used.setdefault(name, [])
            if scheme.scheme_id not in ids:
                ids.append(scheme.scheme_id)
    return used


def profile_form(db: Session, user_id: int, as_of: date | None = None) -> ProfileForm:
    registry = load_registry()
    profile = complete_profile(user_report(db, user_id, as_of), answers_of(db, user_id))
    # Only schemes relevant to this student (education level, stream, ...) decide which
    # questions are asked; see app/profile/relevance.py. Unknown answers keep every scheme.
    needed = _needed_by(relevant_schemes(published_schemes(db), profile, as_of))
    for gate, follow_up in GATES.items():
        if follow_up in needed:
            needed[gate] = needed[follow_up]
    placed = {name for names in SECTIONS.values() for name in names}
    extra = sorted(n for n in needed if n not in placed)
    plan = {**SECTIONS, "other": SECTIONS["other"] + extra}

    values = {name: pv.value for name, pv in profile.values.items()}
    required = required_fields(values)

    sections = []
    for key, names in plan.items():
        fields = []
        for name in names:
            spec = registry.fields.get(name)
            if spec is None or spec.derived_from:
                continue
            pv = profile.get(name)
            method = pv.source.method if pv else None
            from_document = pv is not None and method not in ("typed", "derived")
            if name not in needed and name not in ACADEMIC_DETAILS:
                continue  # no relevant scheme uses it
            if not is_visible(name, values) and not from_document:
                continue  # not relevant for this student (yet)
            fields.append(
                FormField(
                    field=name,
                    type=spec.type,
                    values=options_for(name, values)
                    or ([str(v) for v in spec.values] if spec.values else None),
                    unit=spec.unit,
                    value=pv.value if pv else None,
                    source=None if pv is None else ("typed" if method == "typed" else "document"),
                    document_type=pv.source.document_type if pv else None,
                    locked=pv is not None and method != "typed",
                    needed_by=needed.get(name, []),
                    min=spec.min,
                    max=spec.max,
                    required=name in required,
                    profile_only=name in ACADEMIC_DETAILS,
                    depends_on=SHOW_IF[name][0] if name in SHOW_IF else None,
                    depends_values=[_as_form_text(v) for v in SHOW_IF[name][1]]
                    if name in SHOW_IF
                    else None,
                )
            )
        if fields:
            done = sum(1 for f in fields if f.value is not None)
            sections.append(FormSection(key=key, fields=fields, answered=done, total=len(fields)))
    answered = sum(s.answered for s in sections)
    total = sum(s.total for s in sections)
    return ProfileForm(
        sections=sections,
        answered=answered,
        total=total,
        percent=round(100 * answered / total) if total else 100,
        update_year_reminder=year_reminder(db, user_id, as_of or date.today()),
    )


def academic_year_start(today: date) -> date:
    """1 June of the current academic year. A reminder date only (most Maharashtra
    colleges start in June-July); it decides nothing about eligibility."""
    start = date(today.year, 6, 1)
    return start if today >= start else date(today.year - 1, 6, 1)


def year_reminder(db: Session, user_id: int, today: date) -> bool:
    """True when the typed course year / semester / class was saved before this academic
    year began, so the student has probably moved up a year since."""
    rows = db.scalars(
        select(ProfileAnswer).where(
            ProfileAnswer.user_id == user_id,
            ProfileAnswer.field.in_(["course_year", "current_semester", "school_class"]),
        )
    ).all()
    start = academic_year_start(today)
    return any(r.created_at is not None and r.created_at.date() < start for r in rows)


def save_profile_answers(
    db: Session, user_id: int, body: dict[str, Any], section: str | None = None
) -> dict[str, Any]:
    """Validate and persist typed profile answers for a student or walk-in citizen."""
    from app.profile.validation import check_answers

    registry = load_registry()
    cleaned_body = dict(body)
    for name, value in list(cleaned_body.items()):
        spec = registry.get(name)
        if spec is None or spec.derived_from:
            raise HTTPException(422, {"code": "unknown_field", "field": name})
        checked = value
        if value is not None and spec.type == "date" and isinstance(value, str):
            try:
                checked = date.fromisoformat(value)
            except ValueError:
                checked = value
        if value is not None and not spec.accepts(checked):
            raise HTTPException(422, {"code": "bad_value", "field": name})
        if isinstance(value, str) and spec.type == "string":
            cleaned_body[name] = value.strip()
    today = date.today()
    current = complete_profile(user_report(db, user_id, today), answers_of(db, user_id))
    values = {n: pv.value for n, pv in current.values.items()}
    for name, value in cleaned_body.items():
        if current.get(name) is None or current.values[name].source.method == "typed":
            values[name] = value
    values = {n: v for n, v in values.items() if v is not None}
    errors = check_answers(cleaned_body, values, registry, today, SECTIONS.get(section or ""))
    if errors:
        raise HTTPException(
            422, {"code": "invalid_answers", "errors": [e.model_dump() for e in errors]}
        )
    for name, value in cleaned_body.items():
        db.execute(
            delete(ProfileAnswer).where(
                ProfileAnswer.user_id == user_id, ProfileAnswer.field == name
            )
        )
        if value is not None:
            db.add(ProfileAnswer(user_id=user_id, field=name, value=value))
    typed = [n for n in answers_of(db, user_id) if n not in cleaned_body]
    stale = stale_answers(typed, values)
    if stale:
        db.execute(
            delete(ProfileAnswer).where(
                ProfileAnswer.user_id == user_id, ProfileAnswer.field.in_(stale)
            )
        )
    db.commit()
    return answers_of(db, user_id)
