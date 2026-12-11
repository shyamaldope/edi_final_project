"""Plain-language summary of the student's results, shown inside the conversation
(journey v2, J2, Step 3).

It only REGROUPS what the rule engine already decided (results.service.student_results);
it never decides anything itself. Four groups, in plain words:

  eligible        every encoded rule passes and nothing must be checked by hand
  eligible_check  "Eligible, one thing to check yourself": rules pass, but the scheme
                  has conditions the engine cannot express, or document issues
  need_info       the engine needs more answers (exactly which ones is listed)
  not_eligible    one encoded rule fails: that rule and its GR quote are shown

Only schemes relevant to the student (education level, stream...) are counted, like the
results page. The top three possible schemes come first; "see all" opens the results.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.results.service import DISCLAIMER, student_results
from app.rules.dsl import LocalizedText, iter_conditions
from app.rules.engine import SchemeResult
from app.schemes.versioning import published_schemes

GROUP_ORDER = ["eligible", "eligible_check", "need_info", "not_eligible"]


class FailedRule(BaseModel):
    rule_id: str
    field: str
    quote: str | None = None
    doc_id: str | None = None
    page: int | None = None


class SummaryItem(BaseModel):
    scheme_id: str
    scheme_name: LocalizedText
    group: str
    failed: FailedRule | None = None  # not_eligible: the one rule that failed
    missing: list[str] = []  # need_info: the answers still needed
    manual_checks: int = 0  # eligible_check: conditions to check yourself


class PlainSummary(BaseModel):
    counts: dict[str, int]
    total_schemes: int = 0
    not_applicable: int = 0
    top: list[SummaryItem]  # up to three schemes still possible, best first
    items: list[SummaryItem]  # all relevant schemes, grouped in GROUP_ORDER
    disclaimer: str = DISCLAIMER


def group_of(r: SchemeResult) -> str:
    if r.status == "NOT_ELIGIBLE":
        return "not_eligible"
    if r.status == "CANNOT_DECIDE":
        return "need_info"
    manual = r.unmapped_conditions or r.unverified_rules
    if r.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES" or manual:
        return "eligible_check"
    return "eligible"


def plain_summary(db: Session, user_id: int, as_of: date | None = None) -> PlainSummary:
    results = student_results(db, user_id, as_of)
    hidden = set(results.not_relevant)
    sources = {
        s.scheme_id: {c.id: c for c in iter_conditions(s.criteria)} for s in published_schemes(db)
    }
    items: list[SummaryItem] = []
    for r in results.results:
        if r.scheme_id in hidden:
            continue
        group = group_of(r)
        item = SummaryItem(scheme_id=r.scheme_id, scheme_name=r.scheme_name, group=group)
        if group == "not_eligible" and r.failed_rules:
            cond = sources.get(r.scheme_id, {}).get(r.failed_rules[0])
            item.failed = FailedRule(
                rule_id=r.failed_rules[0],
                field=cond.field if cond else "",
                quote=cond.source.quote if cond and cond.source else None,
                doc_id=cond.source.doc_id if cond and cond.source else None,
                page=cond.source.page if cond and cond.source else None,
            )
        elif group == "need_info":
            item.missing = sorted(set(r.missing_fields))
        elif group == "eligible_check":
            item.manual_checks = len(r.unmapped_conditions) + len(r.unverified_rules)
        items.append(item)
    items.sort(key=lambda i: (GROUP_ORDER.index(i.group), len(i.missing), i.scheme_id))
    counts = {g: sum(1 for i in items if i.group == g) for g in GROUP_ORDER}
    top = [i for i in items if i.group != "not_eligible"][:3]
    return PlainSummary(
        counts=counts,
        total_schemes=len(results.results),
        not_applicable=len(hidden),
        top=top,
        items=items,
    )
