"""Review workflow: open a task for a draft, apply the reviewer's per-rule decisions,
publish, roll back. Every step is audited by the API layer.

    needs_review draft --(validate + diff)--> review task "open"
    reviewer: approve / edit / reject each rule  --> new version "approved"
    reviewer: publish                             --> version "published" (old archived)
"""

import copy
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ReviewTask, Scheme, SchemeVersion
from app.models.base import utcnow
from app.review.diff import diff_dsl
from app.rules.dsl import TODO, SchemeDSL
from app.schemes.versioning import create_version, publish, to_dsl
from app.validation.keys import RuleKey
from app.validation.layers import ValidationReport, validate_scheme


class ReviewError(Exception):
    def __init__(self, message: str, flags: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.flags = flags or []


def published_dsl(db: Session, scheme_id: str) -> SchemeDSL | None:
    row = db.scalar(
        select(SchemeVersion)
        .join(Scheme, SchemeVersion.scheme_pk == Scheme.id)
        .where(Scheme.scheme_id == scheme_id, SchemeVersion.status == "published")
    )
    return to_dsl(row) if row else None


def open_task(
    db: Session,
    version: SchemeVersion,
    *,
    source_id: int | None = None,
    source_text: str | None = None,
    second: list[RuleKey] | None = None,
) -> ReviewTask:
    report = validate_scheme(version.dsl, source_text=source_text, second_extraction=second)
    current = published_dsl(db, version.dsl["scheme_id"])
    diff = diff_dsl(current, report.dsl) if report.dsl else {"error": "draft does not parse"}
    task = ReviewTask(
        scheme_version_id=version.id,
        source_id=source_id,
        status="open",
        validation=report.to_json(),
        confidence=report.scheme_confidence,
        diff=diff,
    )
    db.add(task)
    db.flush()
    return task


def _find(node: dict[str, Any], rule_id: str) -> dict[str, Any] | None:
    if node.get("id") == rule_id and "field" in node:
        return node
    for child in [*node.get("all", []), *node.get("any", [])] + (
        [node["not"]] if "not" in node else []
    ):
        found = _find(child, rule_id)
        if found:
            return found
    return None


def _drop(node: dict[str, Any], rule_ids: set[str]) -> dict[str, Any] | None:
    """Copy of the tree without the rejected rules; empty groups disappear."""
    if "field" in node:
        return None if node["id"] in rule_ids else node
    if "not" in node:
        child = _drop(node["not"], rule_ids)
        return {**node, "not": child} if child else None
    key = "all" if "all" in node else "any"
    kept = [c for c in (_drop(child, rule_ids) for child in node[key]) if c]
    return {**node, key: kept} if kept or node.get("id") == "root" else None


def apply_decisions(
    db: Session,
    task: ReviewTask,
    *,
    decisions: dict[str, str],
    edits: dict[str, dict[str, Any]],
    benefit_amount: int | float | None | str,
    benefit_verified: bool,
    reviewer_id: int,
    comment: str | None,
    source_text: str | None = None,
) -> tuple[SchemeVersion, ValidationReport]:
    if task.status != "open":
        raise ReviewError(f"task is {task.status}, not open")
    draft = copy.deepcopy(task.version.dsl)
    rule_ids = _rule_ids(draft["criteria"])
    missing = [r for r in rule_ids if r not in decisions]
    if missing:
        raise ReviewError(f"decide every rule first: {', '.join(missing)}")
    if any(d not in ("approve", "reject") for d in decisions.values()):
        raise ReviewError("a decision must be 'approve' or 'reject'")

    for rule_id, change in edits.items():
        rule = _find(draft["criteria"], rule_id)
        if rule is None or decisions.get(rule_id) != "approve":
            raise ReviewError(f"can only edit an approved rule; {rule_id} is not")
        for key in ("field", "op", "value"):
            if key in change:
                rule[key] = change[key]
        rule["description"] = "edited by reviewer"
    rejected = {r for r, d in decisions.items() if d == "reject"}
    draft["criteria"] = _drop(draft["criteria"], rejected)
    draft["benefit"]["amount"] = benefit_amount
    draft["benefit"]["amount_verified"] = bool(
        benefit_verified and benefit_amount not in (None, TODO)
    )

    report = validate_scheme(draft, source_text=source_text)
    if not report.passed or report.dsl is None:
        raise ReviewError("the approved rules still have errors", report.to_json()["flags"])
    version = create_version(
        db,
        report.dsl,
        status="approved",
        created_by_id=reviewer_id,
        notes=f"approved from review task {task.id}",
    )
    task.status = "approved"
    task.approved_version_id = version.id
    task.decisions = {"rules": decisions, "edits": edits, "benefit_verified": benefit_verified}
    task.comment = comment
    task.decided_by_id = reviewer_id
    task.decided_at = utcnow()
    task.version.status = "archived"  # the raw draft is superseded by the approved copy
    db.flush()
    return version, report


def _rule_ids(node: dict[str, Any]) -> list[str]:
    if "field" in node:
        return [node["id"]]
    children = node.get("all", []) + node.get("any", []) + ([node["not"]] if "not" in node else [])
    return [r for child in children for r in _rule_ids(child)]


def reject_task(db: Session, task: ReviewTask, reviewer_id: int, comment: str | None) -> None:
    if task.status != "open":
        raise ReviewError(f"task is {task.status}, not open")
    task.status = "rejected"
    task.comment = comment
    task.decided_by_id = reviewer_id
    task.decided_at = utcnow()
    task.version.status = "archived"
    db.flush()


def publish_task(
    db: Session, task: ReviewTask, reviewer_id: int, reviewer_name: str
) -> SchemeVersion:
    if task.status != "approved" or task.approved_version_id is None:
        raise ReviewError("only an approved task can be published")
    version = db.get(SchemeVersion, task.approved_version_id)
    if version is None:
        raise ReviewError("approved version not found")
    report = validate_scheme(version.dsl, as_of=date.today())
    if not report.passed:
        raise ReviewError("validation errors", report.to_json()["flags"])
    if not version.dsl.get("synthetic", False):
        # The reviewer approved every rule against the highlighted GR: that approval is
        # the human verification a real scheme needs before students see it.
        version.dsl = {
            **version.dsl,
            "verification": {
                "status": "verified",
                "last_verified": date.today().isoformat(),
                "source_kind": "gr",
                "gr_cross_checked": True,
                "notes": f"Each rule approved by {reviewer_name} against the GR.",
            },
        }
    publish(db, version, reviewer_id, reviewer_name)
    task.status = "published"
    db.flush()
    return version
