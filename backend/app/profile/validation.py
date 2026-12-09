"""Checks on the answers a student types into the profile form (PUT /api/profile/answers).

Three kinds of check, each giving a short error code the UI translates:
  * range      the registry's min / max (percentage 0-100, income >= 0, ...)
  * logic      values that cannot all be true together (CGPA above the university scale,
               semester that does not belong to the course year, a passing year in the future)
  * required   a question that becomes mandatory because of another answer
               (e.g. "passed SSC = yes" -> SSC percentage), see onboarding.REQUIRED_IF
These are sanity checks on typed answers only. They never decide eligibility.
"""

import re
from datetime import date
from typing import Any

from pydantic import BaseModel

from app.profile.onboarding import YEARS_FOR_LEVEL, is_visible, options_for, required_fields
from app.rules.registry import FieldRegistry


class AnswerError(BaseModel):
    field: str
    code: str  # out_of_range | above_scale | semester_mismatch | future_year | ... | required
    params: dict[str, Any] = {}


def check_answers(
    body: dict[str, Any],
    values: dict[str, Any],
    registry: FieldRegistry,
    today: date,
    section: list[str] | None = None,
) -> list[AnswerError]:
    """`body` = what is being saved now; `values` = the whole profile with `body` applied
    (confirmed document values included, so a document value satisfies "required").
    `section` = the fields of the form section being saved. "Required" is checked only
    then: the form saves one section at a time and a saved section must be complete. Other
    callers (what-if, scripts, tests) may send a subset of answers."""
    errors: list[AnswerError] = []

    def add(field: str, code: str, **params: Any) -> None:
        errors.append(AnswerError(field=field, code=code, params=params))

    # 1. Range (registry min / max) and the choices allowed at the student's level.
    for name, value in body.items():
        spec = registry.get(name)
        if value is None or spec is None:
            continue
        if spec.is_numeric and not spec.in_range(float(value)):
            add(name, "out_of_range", min=spec.min, max=spec.max)
        allowed = options_for(name, values)
        if allowed is not None and str(value) not in allowed:
            add(name, "not_for_level", allowed=allowed)

    # 2. Logic between answers (only reported on a field being saved now).
    scale = values.get("cgpa_scale") or 10
    for name in ("latest_sgpa", "latest_cgpa"):
        val = values.get(name)
        if (name in body or "cgpa_scale" in body) and val is not None and float(val) > float(scale):
            add(name, "above_scale", scale=scale)
    year, semester = values.get("course_year"), values.get("current_semester")
    if (
        isinstance(year, int)
        and isinstance(semester, int)
        and ("current_semester" in body or "course_year" in body)
        and semester not in (2 * year - 1, 2 * year)
    ):
        add("current_semester", "semester_mismatch", year=year, allowed=[2 * year - 1, 2 * year])
    level = values.get("course_level")
    top = YEARS_FOR_LEVEL.get(level) if isinstance(level, str) else None
    if isinstance(year, int) and "course_year" in body and top is not None and year > top:
        add("course_year", "not_for_level", allowed=list(range(1, top + 1)))
    if (
        isinstance(semester, int)
        and "current_semester" in body
        and not isinstance(year, int)
        and top is not None
        and semester > top * 2
    ):
        add("current_semester", "not_for_level", allowed=list(range(1, top * 2 + 1)))
    passing = body.get("last_exam_passing_year")
    if isinstance(passing, int):
        if passing > today.year:
            add("last_exam_passing_year", "future_year", year=today.year)
        dob = values.get("date_of_birth")
        if isinstance(dob, str):
            try:
                dob = date.fromisoformat(dob)
            except ValueError:
                dob = None
        born = dob.year if isinstance(dob, date) else None
        if born is not None and passing < born + 8:
            add("last_exam_passing_year", "before_birth", year=born)
    dob_val = body.get("date_of_birth")
    if dob_val is not None:
        dob_parsed: date | None = None
        if isinstance(dob_val, date):
            dob_parsed = dob_val
        elif isinstance(dob_val, str) and dob_val.strip():
            try:
                dob_parsed = date.fromisoformat(dob_val.strip())
            except ValueError:
                add("date_of_birth", "invalid_dob", min_age=3, max_age=100)
        if dob_parsed is not None:
            not_yet_birthday = (today.month, today.day) < (dob_parsed.month, dob_parsed.day)
            age_years = today.year - dob_parsed.year - int(not_yet_birthday)
            if dob_parsed > today or age_years < 3 or age_years > 100:
                add("date_of_birth", "invalid_dob", min_age=3, max_age=100)
    # Age against course and year (journey v2, J2): "13 years old, third-year BTech" cannot
    # be right. Lenient bounds, see app/intake/plausibility.py. Never an eligibility rule.
    if {"date_of_birth", "course_level", "course_year", "school_class"} & set(body):
        from app.intake.plausibility import age_course_clash  # local: avoids an import cycle

        clash = age_course_clash(values, today)
        if clash is not None:
            field = (
                "date_of_birth"
                if "date_of_birth" in body
                else next(f for f in ("course_year", "school_class", "course_level") if f in body)
            )
            add(field, "age_course_mismatch", **clash.params)
    acad_year = body.get("academic_year")
    if isinstance(acad_year, str) and acad_year.strip():
        m = re.match(r"^(\d{4})(?:-(\d{2,4}))?$", acad_year.strip())
        if not m:
            add("academic_year", "invalid_academic_year")
        else:
            start_yr = int(m.group(1))
            end_raw = m.group(2)
            valid_start = 1990 <= start_yr <= today.year + 1
            valid_end = True
            if end_raw is not None:
                if len(end_raw) == 2:
                    valid_end = int(end_raw) == (start_yr + 1) % 100
                elif len(end_raw) == 4:
                    valid_end = int(end_raw) == start_yr + 1
                else:
                    valid_end = False
            if not (valid_start and valid_end):
                add("academic_year", "invalid_academic_year")

    # 3. Conditionally required, for the form section being saved. Only questions the
    #    student was shown count: the form sends every shown field (empty ones as null), so
    #    a question revealed by this very save (e.g. CGPA after "grade points") is asked next.
    for name in sorted(required_fields(values)):
        shown = section is not None and name in section and name in body
        if shown and values.get(name) is None and is_visible(name, values):
            add(name, "required")
    return errors
