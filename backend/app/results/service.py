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
from app.profile.relevance import for_other_level, relevant_schemes
from app.results.roadmap import RoadmapItem, build_roadmap
from app.rules.dsl import SchemeDSL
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


class RulesReview(BaseModel):
    """Has a person checked this scheme's rules against the official source? (J1)

    Shown on every result and report: "Rules reviewed by <name> on <date>", or
    "Rules not yet reviewed by a person" when `reviewed_by` is None. Never more than is true.
    """

    reviewed_by: str | None = None
    reviewed_on: date | None = None


def rules_review_of(scheme: SchemeDSL) -> RulesReview:
    v = scheme.verification
    if v.reviewed_by and v.reviewed_on:
        return RulesReview(reviewed_by=v.reviewed_by, reviewed_on=v.reviewed_on)
    return RulesReview()


def review_text(review: RulesReview | None) -> str:
    """The honest rules-review line (journey v2 section 3). Never claims more than is true."""
    if review is not None and review.reviewed_by and review.reviewed_on:
        return f"Rules reviewed by {review.reviewed_by} on {review.reviewed_on.isoformat()}"
    return "Rules not yet reviewed by a person"


class StudentResults(BaseModel):
    as_of: date
    results: list[SchemeResult]
    roadmap: list[RoadmapItem]
    benefit: BenefitSummary
    consistency: ConsistencyReport
    answers: dict[str, Any]
    questions: list[Question]
    # Schemes whose official page is for other education levels (catalogue data, not an
    # eligibility decision): shown apart so a Class 6 student does not see degree schemes.
    other_level: list[str] = []
    # Schemes set aside from questions and the document checklist (other level, or a rule
    # on the student's level / stream / gender / domicile / category already fails).
    not_relevant: list[str] = []
    # Per scheme id: reviewed by a person, or not yet (journey v2 section 3).
    rules_review: dict[str, RulesReview] = {}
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
    _add_implied(profile)
    return profile


# Education levels that can only be reached after passing SSC (10th). ITI is left out on
# purpose: some ITI trades admit students after the 8th standard.
AFTER_SSC_LEVELS = {"hsc", "diploma", "ug", "pg", "phd"}


def _add_implied(profile: Profile) -> None:
    """Values that follow directly from the student's own answers, so we do not ask twice.

    * Studying in 11th/12th, a diploma, a degree, PG or PhD  ->  passed SSC = yes.
    * "Do you have a disability?" = no                        ->  disability % = 0.
    Each implied value keeps the trust of the answer it comes from (method "derived") and
    never replaces a value from a document or a typed answer.
    """
    level = profile.get("course_level")
    if level is not None and level.value in AFTER_SSC_LEVELS and profile.get("passed_ssc") is None:
        source = ValueSource(method="derived", trust=level.source.trust)
        profile.values["passed_ssc"] = ProfileValue(value=True, source=source)
    disability = profile.get("has_disability")
    if (
        disability is not None
        and disability.value is False
        and profile.get("disability_percentage") is None
    ):
        source = ValueSource(method="derived", trust=disability.source.trust)
        profile.values["disability_percentage"] = ProfileValue(value=0, source=source)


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


def answerable_fields(results: list[SchemeResult], profile: Profile) -> list[Question]:
    """Missing answers the student may type, asked the same way as the profile form:
    * a derived field (age) is asked through its source (date of birth);
    * a question the form hides for this student (wrong education level) is not asked;
    * a follow-up behind an unanswered yes/no gate asks the gate first
      (disability % -> "Do you have a disability?")."""
    # Local import: onboarding imports this module.
    from app.profile.onboarding import GATES, is_visible

    registry = load_registry()
    values = {n: pv.value for n, pv in profile.values.items()}
    gate_of = {follow_up: gate for gate, follow_up in GATES.items()}
    names: set[str] = set()
    for name in {f for r in results for f in r.missing_fields}:
        spec = registry.fields.get(name)
        if spec is not None and spec.derived_from:
            name = spec.derived_from
        gate = gate_of.get(name)
        if gate is not None and values.get(gate) is None and is_visible(gate, values):
            name = gate
        if is_visible(name, values):
            names.add(name)
    questions = []
    for name in sorted(names):
        spec = registry.fields.get(name)
        if spec is None or spec.derived_from:
            continue
        values_list = [str(v) for v in spec.values] if spec.values else None
        questions.append(Question(field=name, type=spec.type, values=values_list, unit=spec.unit))
    return questions


def student_results(db: Session, user_id: int, as_of: date | None = None) -> StudentResults:
    today = as_of or date.today()
    report = user_report(db, user_id, today)
    answers = answers_of(db, user_id)
    profile = complete_profile(report, answers)
    schemes = published_schemes(db)
    results = sort_results(evaluate_all(schemes, profile, today))
    # Questions and fix-it steps only for schemes relevant to this student (education
    # level, stream, ...): a Class 6 student is never asked about CAP admission. The
    # engine's result for every scheme is still returned unchanged.
    relevant = relevant_schemes(schemes, profile, today)
    relevant_ids = {s.scheme_id for s in relevant}
    relevant_results = [r for r in results if r.scheme_id in relevant_ids]
    done = set(db.scalars(select(RoadmapStep.key).where(RoadmapStep.user_id == user_id)).all())
    roadmap = build_roadmap(relevant, profile, relevant_results, report, today, done)
    return StudentResults(
        as_of=today,
        results=results,
        roadmap=roadmap,
        benefit=benefit_summary(results),
        consistency=report,
        answers=answers,
        questions=answerable_fields(relevant_results, profile),
        other_level=[s.scheme_id for s in schemes if for_other_level(s, profile)],
        not_relevant=[r.scheme_id for r in results if r.scheme_id not in relevant_ids],
        rules_review={s.scheme_id: rules_review_of(s) for s in schemes},
    )
