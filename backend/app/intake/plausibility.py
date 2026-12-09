"""Plausibility checks before anything a student says is saved (journey v2, J2, Step 1).

Rules in code, never the LLM. If something cannot all be true together, the conversation
asks ONE clarifying question and saves nothing until it is clear. It never silently
picks one of the values.

  age_course_mismatch   "13 years old, third-year BTech": the age is below the lowest
                        plausible age for that course and year -> ask the date of birth.
  several_levels        two different current education levels -> ask the level.
  income_no_unit        "income 2": lakh or rupees? -> ask the income.
  impossible_date       a date that does not exist or lies in the future -> ask it again.

The minimum ages below are deliberately LENIENT sanity bounds (about two years below the
usual age), not official rules and not eligibility conditions. They only catch input that
cannot be right. A student older than usual is never questioned.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

# Lowest plausible age in the FIRST year of each level; each later year adds one.
# School classes use class + 3 (class 1 at age 4 or more).
MIN_AGE_FIRST_YEAR: dict[str, int] = {
    "hsc": 15,  # 11th
    "iti": 14,
    "diploma": 15,
    "ug": 16,
    "pg": 20,
    "phd": 21,
}
MIN_AGE_NO_CLASS: dict[str, int] = {"pre_matric": 4, "ssc": 12}


class Clarification(BaseModel):
    code: str  # age_course_mismatch | several_levels | income_no_unit | impossible_date
    ask: str  # the field the next question asks for
    fields: list[str]  # the values that do not fit together (shown to the student)
    params: dict[str, Any] = {}


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def age_from_birth(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def minimum_age(values: dict[str, Any]) -> int | None:
    """Lowest plausible age for the course / class in `values` (None = nothing to check)."""
    level = values.get("course_level")
    if not isinstance(level, str):
        return None
    school_class = values.get("school_class")
    if level in MIN_AGE_NO_CLASS:
        if isinstance(school_class, int):
            return school_class + 3
        return MIN_AGE_NO_CLASS[level]
    first = MIN_AGE_FIRST_YEAR.get(level)
    if first is None:
        return None
    year = values.get("course_year")
    return first + (year - 1 if isinstance(year, int) and year >= 1 else 0)


def age_course_clash(
    values: dict[str, Any], today: date, stated_age: int | None = None
) -> Clarification | None:
    """The stated age (or the age from the date of birth) is below the minimum plausible
    age for the course and year. Both ages are checked when both are known."""
    lowest = minimum_age(values)
    if lowest is None:
        return None
    ages: list[int] = []
    if stated_age is not None:
        ages.append(stated_age)
    birth = _as_date(values.get("date_of_birth")) if values.get("date_of_birth") else None
    if birth is not None and birth <= today:
        ages.append(age_from_birth(birth, today))
    young = [a for a in ages if a < lowest]
    if not young:
        return None
    involved = [f for f in ("course_level", "course_year", "school_class") if f in values]
    return Clarification(
        code="age_course_mismatch",
        ask="date_of_birth",
        fields=[*involved, "date_of_birth"],
        params={"age": min(young), "min_age": lowest},
    )


def check_said(
    new_values: dict[str, Any],
    current: dict[str, Any],
    today: date,
    stated_age: int | None = None,
    unclear: dict[str, str] | None = None,
) -> list[Clarification]:
    """All clarifications for what the student just said (`new_values`), checked against
    what is already known (`current`). Empty list = nothing implausible."""
    out: list[Clarification] = []
    for field, why in (unclear or {}).items():
        if field == "course_level":
            out.append(Clarification(code="several_levels", ask="course_level", fields=[field]))
        elif field == "annual_family_income":
            out.append(
                Clarification(code="income_no_unit", ask="annual_family_income", fields=[field])
            )
        else:
            out.append(Clarification(code=why, ask=field, fields=[field]))
    birth_raw = new_values.get("date_of_birth")
    if birth_raw is not None:
        birth = _as_date(birth_raw)
        if birth is None or birth > today:
            out.append(
                Clarification(code="impossible_date", ask="date_of_birth", fields=["date_of_birth"])
            )
    merged = {**current, **new_values}
    if any(c.ask == "date_of_birth" for c in out):
        merged.pop("date_of_birth", None)
    # Only when this utterance says something about age or course (an old stored clash is
    # reported by the form's own checks, not repeated on every sentence).
    touches = set(new_values) & {"course_level", "course_year", "school_class", "date_of_birth"}
    clash = age_course_clash(merged, today, stated_age) if touches or stated_age else None
    if clash is not None:
        out.append(clash)
    return out
