"""Fix-it roadmap (SPEC F7).

For every problem that blocks a scheme (missing/invalid document, document issue,
missing value) we pick the curated guide from data/fix_guides.yaml. No advice is
generated: the text is fixed, only selected and ordered.

Ordered by impact: for each fix we re-run the rule engine on a copy of the profile
where that problem is solved, and count the schemes it unlocks and the VERIFIED
benefit amount they carry. Fixes that unlock the most come first.
"""

from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from app.consistency.checker import ConsistencyReport
from app.rules.dsl import SchemeDSL
from app.rules.engine import SchemeResult, evaluate_all
from app.rules.profile import DocumentState, Profile, ProfileValue, ValueSource, financial_year_of

GUIDES_PATH = Path(__file__).resolve().parents[2] / "data" / "fix_guides.yaml"
RANK = {"ELIGIBLE": 3, "ELIGIBLE_BUT_DOCUMENT_ISSUES": 2, "CANNOT_DECIDE": 1, "NOT_ELIGIBLE": 0}
OPEN = ("ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES")
GUIDE_FOR = {
    "missing_document": "missing_document",
    "wrong_financial_year": "wrong_financial_year",
    "expired": "expired",
    "name_mismatch": "name_mismatch",
    "father_name_mismatch": "name_mismatch",
    "date_of_birth_mismatch": "date_of_birth_mismatch",
    "caste_validity_missing": "caste_validity_missing",
    "field_not_read": "unreadable",
    "unknown_type": "unreadable",
    "image_quality": "unreadable",
    "future_issue_date": "unreadable",  # usually a misread date
    "missing_value": "missing_value",
}


@cache
def load_guides() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(GUIDES_PATH.read_text("utf-8"))
    guides: dict[str, Any] = data["guides"]
    return guides


class RoadmapItem(BaseModel):
    key: str  # stable id, used to mark the step as done
    code: str  # the issue code (consistency.codes.* in the UI)
    guide: str  # key in fix_guides.yaml
    severity: str  # fail | warn
    document_type: str | None = None
    field: str | None = None
    affected_schemes: list[str]  # schemes this problem blocks or affects
    unlocks: list[str]  # schemes that become eligible if this is fixed
    unlock_amount: float  # verified benefit of those schemes
    office: str | None
    typical_time: str | None
    text: dict[str, Any]  # {"en": {title, why, steps}, "mr": ..., "hi": ...}
    done: bool = False  # the student marked it done; it stays until the re-check passes


def _fresh_document(doc_type: str, as_of: date, doc_id: str = "simulated") -> DocumentState:
    return DocumentState(document_id=doc_id, type=doc_type, financial_year=financial_year_of(as_of))


def apply_fix(
    profile: Profile, code: str, doc_type: str | None, field: str | None, as_of: date
) -> Profile:
    """A copy of the profile as it would be after this fix."""
    fixed = profile.model_copy(deep=True)
    if code in ("missing_document", "caste_validity_missing"):
        target = "caste_validity_certificate" if code == "caste_validity_missing" else doc_type
        if target:
            fixed.documents.append(_fresh_document(target, as_of))
            if target == "caste_validity_certificate":
                fixed.values["has_caste_validity"] = ProfileValue(
                    value=True, source=ValueSource(method="simulated", trust="low")
                )
        return fixed
    # A problem on an existing document: replace it with a fresh, valid one.
    docs = []
    for doc in fixed.documents:
        if doc.type == doc_type:
            others = [i for i in doc.issues if i.code != code]
            fresh = _fresh_document(doc.type, as_of, doc.document_id)
            fresh.issues = others
            docs.append(fresh)
        else:
            docs.append(doc)
    fixed.documents = docs
    return fixed


def _problems(
    results: list[SchemeResult], report: ConsistencyReport
) -> dict[tuple[str, str | None, str | None], tuple[str, set[str]]]:
    """(code, document type, field) -> (severity, affected schemes)."""
    found: dict[tuple[str, str | None, str | None], tuple[str, set[str]]] = {}

    def add(key: tuple[str, str | None, str | None], severity: str, scheme: str | None) -> None:
        old_sev, schemes = found.get(key, (severity, set()))
        if scheme:
            schemes.add(scheme)
        found[key] = ("fail" if "fail" in (old_sev, severity) else "warn", schemes)

    for r in results:
        if r.status == "NOT_ELIGIBLE":
            continue  # a document fix cannot change a failed rule
        for check in r.document_checks:
            if check.status == "missing" and check.mandatory:
                add(("missing_document", check.type, None), "fail", r.scheme_id)
            for issue in check.issues:
                add((issue.code, check.type, issue.field), issue.severity, r.scheme_id)
        for name in r.missing_fields:
            add(("missing_value", None, name), "warn", r.scheme_id)
    # Consistency problems that no scheme check covers are still worth fixing.
    for problem in report.issues:
        doc = problem.documents[0] if problem.documents else None
        doc_type = doc.doc_type if doc else problem.detail.get("doc_type")
        if problem.code == "missing_document":
            continue  # only documents a scheme asks for (handled above)
        add((problem.code, doc_type, problem.field), problem.severity, None)
    return found


def build_roadmap(
    schemes: list[SchemeDSL],
    profile: Profile,
    results: list[SchemeResult],
    report: ConsistencyReport,
    as_of: date,
    done_keys: set[str],
) -> list[RoadmapItem]:
    guides = load_guides()
    before = {r.scheme_id: r for r in results}
    items: list[RoadmapItem] = []
    for (code, doc_type, field), (severity, affected) in _problems(results, report).items():
        guide_key = GUIDE_FOR.get(code, "other_mismatch" if code.endswith("_mismatch") else "")
        if guide_key not in guides:
            continue
        unlocks: list[str] = []
        amount = 0.0
        if code != "missing_value":
            after = evaluate_all(schemes, apply_fix(profile, code, doc_type, field, as_of), as_of)
            for r in after:
                old = before[r.scheme_id]
                if r.status in OPEN and RANK[r.status] > RANK[old.status]:
                    unlocks.append(r.scheme_id)
                    amount += r.benefit_amount or 0
        guide = guides[guide_key]
        key = f"{code}:{doc_type or ''}:{field or ''}"
        items.append(
            RoadmapItem(
                key=key,
                code=code,
                guide=guide_key,
                severity=severity,
                document_type=doc_type,
                field=field,
                affected_schemes=sorted(affected),
                unlocks=sorted(unlocks),
                unlock_amount=amount,
                office=guide.get("office"),
                typical_time=guide.get("typical_time"),
                text={lang: guide[lang] for lang in ("en", "mr", "hi") if lang in guide},
                done=key in done_keys,
            )
        )
    items.sort(
        key=lambda i: (
            -len(i.unlocks),
            -i.unlock_amount,
            -len(i.affected_schemes),
            i.severity != "fail",
            i.key,
        )
    )
    return items
