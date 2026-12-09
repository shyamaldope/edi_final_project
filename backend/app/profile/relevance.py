"""Which published schemes are *relevant* to a student: used to decide which profile
questions to ask, which missing answers to request and which documents to list.

Relevance is NOT eligibility. The rule engine still evaluates every published scheme and
its verdict is never changed here (CLAUDE.md rule 1). A scheme is only set aside from the
student's questions and checklist when one of two plain facts holds:

1. **Education level.** The student's education level is known and is not one of the
   levels the scheme's official page is for (`catalogue.education_levels`, recorded from
   the official source). An empty list means "any level". Example: a Class 6 student is
   not asked hostel or CAP-admission questions for a degree-college hostel allowance.
2. **A rule on a stable answer already fails.** A condition on one of `SCOPE_FIELDS`
   (education level, stream, gender, domicile, category) definitely fails, so no other
   answer can change the engine's result (three-valued logic: unknown stays unknown).
   Example: an OPEN-category student is not asked for a caste validity certificate that
   only an ST scheme uses.

Unknown values never set a scheme aside: while the level is unknown, every scheme stays.
"""

from datetime import date
from typing import Any

from app.rules.dsl import AllGroup, AnyGroup, Condition, NotGroup, SchemeDSL
from app.rules.engine import Outcome, evaluate_condition
from app.rules.profile import Profile

# Answers that rarely change and that scheme rules use to say who a scheme is for.
SCOPE_FIELDS = {"course_level", "course_stream", "gender", "domicile_state", "category"}


def _scope_outcome(node: Any, profile: Profile, as_of: date) -> Outcome:
    """Evaluate the criteria using only the scope fields; everything else is 'unknown'."""
    if isinstance(node, Condition):
        if node.field not in SCOPE_FIELDS or node.op == "exists":
            return "unknown"
        return evaluate_condition(node, profile, as_of).result
    if isinstance(node, AllGroup):
        kids = [_scope_outcome(c, profile, as_of) for c in node.all]
        if "fail" in kids:
            return "fail"
        return "unknown" if "unknown" in kids else "pass"
    if isinstance(node, AnyGroup):
        kids = [_scope_outcome(c, profile, as_of) for c in node.any]
        if "pass" in kids:
            return "pass"
        return "unknown" if "unknown" in kids else "fail"
    if isinstance(node, NotGroup):
        kid = _scope_outcome(node.not_, profile, as_of)
        return {"pass": "fail", "fail": "pass", "unknown": "unknown"}[kid]  # type: ignore[return-value]
    return "unknown"


def for_other_level(scheme: SchemeDSL, profile: Profile) -> bool:
    """True when the scheme's official page is for other education levels only."""
    level = profile.get("course_level")
    levels = scheme.catalogue.education_levels
    return bool(levels) and level is not None and level.value not in levels


def is_relevant(scheme: SchemeDSL, profile: Profile, as_of: date | None = None) -> bool:
    if for_other_level(scheme, profile):
        return False
    return _scope_outcome(scheme.criteria, profile, as_of or date.today()) != "fail"


def relevant_schemes(
    schemes: list[SchemeDSL], profile: Profile, as_of: date | None = None
) -> list[SchemeDSL]:
    return [s for s in schemes if is_relevant(s, profile, as_of)]
