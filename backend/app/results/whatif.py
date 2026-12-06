"""What-if simulator (SPEC F8).

The student changes a few things ("if my income certificate showed Rs. X", "if I
had the caste validity certificate", "if I move to the next year"); the SAME rule
engine re-runs on a simulated copy of the profile. Simulated values are marked
method="simulated" so they can never be mistaken for real ones, and the result
is labelled "simulation, not your current status" in the UI.
"""

import time
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from app.results.roadmap import RANK, apply_fix
from app.rules.dsl import SchemeDSL
from app.rules.engine import EligibilityStatus, evaluate_all
from app.rules.profile import TRUST_BY_METHOD, Profile, ProfileValue, ValueSource
from app.rules.registry import load_registry

SIMULATED = ValueSource(method="simulated", trust=TRUST_BY_METHOD["simulated"])


class WhatIfRequest(BaseModel):
    values: dict[str, Any] = {}  # field -> simulated value (registry fields only)
    add_documents: list[str] = Field(default_factory=list)  # document types to pretend you have
    fix_issues: list[str] = Field(default_factory=list)  # "code:doc_type" to pretend fixed


class WhatIfChange(BaseModel):
    scheme_id: str
    before: EligibilityStatus
    after: EligibilityStatus
    direction: str  # unlocked | locked | same


class WhatIfResult(BaseModel):
    simulation: bool = True
    changes: list[WhatIfChange]
    unlocked: list[str]
    locked: list[str]
    elapsed_ms: float


class WhatIfError(ValueError):
    pass


def simulate(profile: Profile, request: WhatIfRequest, as_of: date) -> Profile:
    registry = load_registry()
    sim = profile.model_copy(deep=True)
    for name, value in request.values.items():
        spec = registry.get(name)
        if spec is None or spec.derived_from:
            raise WhatIfError(f"unknown_field:{name}")
        if not spec.accepts(value):
            raise WhatIfError(f"bad_value:{name}")
        sim.values[name] = ProfileValue(value=value, source=SIMULATED)
    for doc_type in request.add_documents:
        sim = apply_fix(sim, "missing_document", doc_type, None, as_of)
    for item in request.fix_issues:
        code, _, doc_type = item.partition(":")
        sim = apply_fix(sim, code, doc_type or None, None, as_of)
    return sim


def what_if(
    schemes: list[SchemeDSL], profile: Profile, request: WhatIfRequest, as_of: date
) -> WhatIfResult:
    started = time.perf_counter()
    before = {r.scheme_id: r.status for r in evaluate_all(schemes, profile, as_of)}
    after = evaluate_all(schemes, simulate(profile, request, as_of), as_of)
    changes = []
    for r in after:
        old = before[r.scheme_id]
        direction = (
            "unlocked"
            if RANK[r.status] > RANK[old]
            else "locked"
            if RANK[r.status] < RANK[old]
            else "same"
        )
        changes.append(
            WhatIfChange(scheme_id=r.scheme_id, before=old, after=r.status, direction=direction)
        )
    return WhatIfResult(
        changes=changes,
        unlocked=[c.scheme_id for c in changes if c.direction == "unlocked"],
        locked=[c.scheme_id for c in changes if c.direction == "locked"],
        elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
    )
