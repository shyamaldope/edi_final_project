"""Readiness snapshot: a small summary of a student's latest results.

    not_started  no checked document yet
    ready        at least one scheme is ELIGIBLE (documents complete for it)
    issues       documents uploaded, but no scheme is fully ready yet

`issues` lists the blocking fix-it problems as "code:document" strings (no values,
no documents), which is all an institute ever sees (SPEC F14, §9).
"""

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, ReadinessSnapshot
from app.results.roadmap import RoadmapItem
from app.results.service import student_results
from app.rules.engine import SchemeResult


def summarize(
    results: list[SchemeResult], roadmap: list[RoadmapItem], has_documents: bool
) -> dict[str, object]:
    eligible = sum(r.status == "ELIGIBLE" for r in results)
    # Only real blockers: a problem in a document the student HAS (wrong FY, expired,
    # name mismatch...), or anything blocking a scheme that is eligible except for
    # documents. "No disability certificate" is not an issue for most students.
    almost = {r.scheme_id for r in results if r.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES"}
    issues = [
        f"{i.code}:{i.document_type or i.field or ''}"
        for i in roadmap
        if not i.done
        and (
            i.code not in ("missing_document", "missing_value") or almost & set(i.affected_schemes)
        )
    ]
    if not has_documents:
        status = "not_started"
    elif eligible:
        status = "ready"
    else:
        status = "issues"
    return {
        "status": status,
        "eligible": eligible,
        "with_issues": sum(r.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES" for r in results),
        "cannot_decide": sum(r.status == "CANNOT_DECIDE" for r in results),
        "issues": issues,
    }


def save_snapshot(db: Session, user_id: int, summary: dict[str, object]) -> ReadinessSnapshot:
    snap = db.get(ReadinessSnapshot, user_id)
    if snap is None:
        snap = ReadinessSnapshot(user_id=user_id)
        db.add(snap)
    for key, value in summary.items():
        setattr(snap, key, value)
    snap.computed_at = datetime.now(UTC)
    return snap


def has_documents(db: Session, user_id: int) -> bool:
    found = db.scalar(
        select(Document.id).where(Document.user_id == user_id, Document.status == "ready").limit(1)
    )
    return found is not None


def refresh_snapshot(db: Session, user_id: int, as_of: date | None = None) -> ReadinessSnapshot:
    """Recompute one student's results with the rule engine and store the summary."""
    res = student_results(db, user_id, as_of)
    return save_snapshot(
        db, user_id, summarize(res.results, res.roadmap, has_documents(db, user_id))
    )
