"""Builds a student's results: profile -> rule engine -> roadmap + benefit summary.

The profile comes from the consistency checker (values from the most trusted
document), plus:
* `has_caste_validity`: derived from having a caste validity certificate;
* typed answers for fields no document provides (LOW trust, never override a
  document value).

The rule engine alone decides eligibility (CLAUDE.md rule 1).
"""

from datetime import date
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consistency.checker import ConsistencyReport
from app.consistency.service import user_report
from app.models import ProfileAnswer, RoadmapStep
from app.results.roadmap import RoadmapItem, build_roadmap
from app.rules.engine import SchemeResult, evaluate_all
from app.rules.profile import TRUST_BY_METHOD, Profile, ProfileValue, ValueSource
from app.rules.registry import load_registry
from app.schemes.versioning import published_schemes

DISCLAIMER = "Pre-check only. Final verification by the government authority."
STATUS_ORDER = ["ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES", "CANNOT_DECIDE", "NOT_ELIGIBLE"]


class BenefitSummary(BaseModel):
    """Only verified amounts are added up (SPEC F9); others are listed, not guessed."""

    total_verified: float
    schemes_with_amount: int
    schemes_without_verified_amount: list[str]


class Question(BaseModel):
    """A field some scheme needs that no document provided: the student may type it."""

    field: str
    type: str  # integer | number | boolean | enum | string | date
    values: list[str] | None = None  # allowed values for enums
    unit: str | None = None


class StudentResults(BaseModel):
    as_of: date
    results: list[SchemeResult]
    roadmap: list[RoadmapItem]
    benefit: BenefitSummary
    consistency: ConsistencyReport
    answers: dict[str, Any]
    questions: list[Question]
    disclaimer: str = DISCLAIMER


def answers_of(db: Session, user_id: int) -> dict[str, Any]:
    rows = db.scalars(select(ProfileAnswer).where(ProfileAnswer.user_id == user_id)).all()
    return {r.field: r.value for r in rows}


def complete_profile(report: ConsistencyReport, answers: dict[str, Any]) -> Profile:
    """Consistency profile + derived and typed values."""
    profile = report.profile.model_copy(deep=True)
    validity_docs = profile.documents_of_type("caste_validity_certificate")
    if validity_docs and "has_caste_validity" not in profile.values:
        profile.values["has_caste_validity"] = ProfileValue(
            value=True,
            source=ValueSource(
                method="derived",
                trust=TRUST_BY_METHOD["derived"],
                document_id=validity_docs[0].document_id,
                document_type="caste_validity_certificate",
            ),
        )
    typed = ValueSource(method="typed", trust=TRUST_BY_METHOD["typed"])
    for name, value in answers.items():
        if name not in profile.values and value is not None:
            profile.values[name] = ProfileValue(value=value, source=typed)
    return profile


def sort_results(results: list[SchemeResult]) -> list[SchemeResult]:
    return sorted(results, key=lambda r: (STATUS_ORDER.index(r.status), r.scheme_id))


def benefit_summary(results: list[SchemeResult]) -> BenefitSummary:
    eligible = [r for r in results if r.status in ("ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES")]
    with_amount = [r for r in eligible if r.benefit_amount is not None]
    return BenefitSummary(
        total_verified=sum(r.benefit_amount or 0 for r in with_amount),
        schemes_with_amount=len(with_amount),
        schemes_without_verified_amount=[r.scheme_id for r in eligible if r.benefit_amount is None],
    )


def answerable_fields(results: list[SchemeResult]) -> list[Question]:
    """Missing fields the student may type (registry fields, not derived ones)."""
    registry = load_registry()
    missing = {f for r in results for f in r.missing_fields}
    questions = []
    for name in sorted(missing):
        spec = registry.fields.get(name)
        if spec is None or spec.derived_from:
            continue
        values = [str(v) for v in spec.values] if spec.values else None
        questions.append(Question(field=name, type=spec.type, values=values, unit=spec.unit))
    return questions


def student_results(db: Session, user_id: int, as_of: date | None = None) -> StudentResults:
    today = as_of or date.today()
    report = user_report(db, user_id, today)
    answers = answers_of(db, user_id)
    profile = complete_profile(report, answers)
    schemes = published_schemes(db)
    results = sort_results(evaluate_all(schemes, profile, today))
    done = set(db.scalars(select(RoadmapStep.key).where(RoadmapStep.user_id == user_id)).all())
    roadmap = build_roadmap(schemes, profile, results, report, today, done)
    return StudentResults(
        as_of=today,
        results=results,
        roadmap=roadmap,
        benefit=benefit_summary(results),
        consistency=report,
        answers=answers,
        questions=answerable_fields(results),
    )
