"""'What changed' after the student confirms a document (journey v2, Step 6).

The rule engine already re-runs on confirmed data every time. This module only compares
two runs of it, before and after the confirmation, and says in plain terms:
  * which schemes moved (e.g. "Need more information" -> "Eligible");
  * which documents the schemes the student can still get still need;
  * how many questions are still open for those schemes.

It decides nothing (CLAUDE.md rule 1): every status comes from the engine unchanged.
"""

from datetime import date

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.consistency.service import user_report
from app.profile.relevance import relevant_schemes
from app.results.service import answers_of, complete_profile
from app.rules.dsl import LocalizedText
from app.rules.engine import SchemeResult, evaluate_all
from app.rules.profile import Profile
from app.schemes.versioning import published_schemes

STILL_NEEDS_SHOWN = 3  # documents named in the message, most needed first


class Snapshot(BaseModel):
    """The engine's results, and which schemes are relevant to the student, at one moment."""

    results: dict[str, SchemeResult]
    relevant: set[str]


class SchemeMove(BaseModel):
    scheme_id: str
    scheme_name: LocalizedText
    before: str  # engine status before the confirmation
    after: str


class StillNeeded(BaseModel):
    doc_type: str
    schemes: list[str]  # still-possible schemes that require it and do not have it yet


class WhatChanged(BaseModel):
    moved: list[SchemeMove]
    still_needs: list[StillNeeded]
    questions_open: int  # answers still missing for schemes the student can still get


def take_snapshot(db: Session, user_id: int, today: date) -> Snapshot:
    """The same profile and engine run as the results page (results/service.py)."""
    profile: Profile = complete_profile(user_report(db, user_id, today), answers_of(db, user_id))
    schemes = published_schemes(db)
    results = {r.scheme_id: r for r in evaluate_all(schemes, profile, today)}
    relevant = {s.scheme_id for s in relevant_schemes(schemes, profile, today)}
    return Snapshot(results=results, relevant=relevant)


def still_possible(snap: Snapshot) -> list[SchemeResult]:
    """Relevant schemes the engine has not ruled out."""
    return [
        r for sid, r in snap.results.items() if sid in snap.relevant and r.status != "NOT_ELIGIBLE"
    ]


def what_changed(before: Snapshot, after: Snapshot) -> WhatChanged:
    # A move is reported for schemes the student sees (relevant before or after).
    shown = before.relevant | after.relevant
    moved = [
        SchemeMove(
            scheme_id=sid,
            scheme_name=new.scheme_name,
            before=before.results[sid].status,
            after=new.status,
        )
        for sid, new in after.results.items()
        if sid in shown and sid in before.results and before.results[sid].status != new.status
    ]
    possible = still_possible(after)
    needs: dict[str, list[str]] = {}
    for r in possible:
        for check in r.document_checks:
            if check.mandatory and check.status == "missing":
                needs.setdefault(check.type, []).append(r.scheme_id)
    still_needs = [
        StillNeeded(doc_type=doc_type, schemes=sorted(ids))
        for doc_type, ids in sorted(needs.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ][:STILL_NEEDS_SHOWN]
    open_fields = {name for r in possible for name in r.missing_fields}
    return WhatChanged(
        moved=sorted(moved, key=lambda m: m.scheme_id),
        still_needs=still_needs,
        questions_open=len(open_fields),
    )
