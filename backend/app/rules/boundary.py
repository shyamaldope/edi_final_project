"""Boundary-test generator (SPEC §5 layer 7, Phase 1 deliverable).

For every numeric rule like `annual_family_income <= 250000` we build probes at
limit-1, limit and limit+1 and say what the rule MUST answer for each. The engine
is then run on each probe; if any answer differs, the rule (or engine) is wrong.

Expected answers are computed with plain arithmetic here, independently of the
engine's `_compare`, so this is a real cross-check.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.rules.dsl import TODO, Condition, SchemeDSL, iter_conditions
from app.rules.engine import evaluate_condition
from app.rules.profile import Profile
from app.rules.registry import FieldRegistry, load_registry


@dataclass(frozen=True)
class Probe:
    rule_id: str
    field: str
    value: float
    expected: str  # "pass" | "fail"


@dataclass(frozen=True)
class BoundaryFailure:
    probe: Probe
    got: str


def _step(field_type: str) -> float:
    return 1 if field_type == "integer" else 0.5


def _expected(op: str, value: float, limit: Any) -> str:
    if op == "between":
        low, high = limit
        return "pass" if low <= value and value <= high else "fail"
    table = {
        "<": value < limit,
        "<=": value <= limit,
        ">": value > limit,
        ">=": value >= limit,
        "==": value == limit,
        "!=": value != limit,
    }
    return "pass" if table[op] else "fail"


def probes_for(cond: Condition, registry: FieldRegistry) -> list[Probe]:
    spec = registry.get(cond.field)
    if spec is None or not spec.is_numeric or cond.value == TODO:
        return []
    if cond.op not in ("<", "<=", ">", ">=", "==", "!=", "between"):
        return []
    step = _step(spec.type)
    limits: list[Any] = []
    if isinstance(cond.value, list):
        limits.extend(cond.value)
    else:
        limits.append(cond.value)
    probes: list[Probe] = []
    for limit in limits:
        if not isinstance(limit, int | float) or isinstance(limit, bool):
            continue
        for v in (limit - step, limit, limit + step):
            value = int(v) if spec.type == "integer" else float(v)
            probes.append(Probe(cond.id, cond.field, value, _expected(cond.op, value, cond.value)))
    return probes


def run_boundary_tests(
    scheme: SchemeDSL, as_of: date | None = None, registry: FieldRegistry | None = None
) -> tuple[list[Probe], list[BoundaryFailure]]:
    """Return (all probes, probes where the engine disagreed with the expectation)."""
    reg = registry or load_registry()
    today = as_of or date.today()
    probes: list[Probe] = []
    failures: list[BoundaryFailure] = []
    for cond in iter_conditions(scheme.criteria):
        for probe in probes_for(cond, reg):
            probes.append(probe)
            got = evaluate_condition(
                cond, Profile.from_plain({probe.field: probe.value}), today
            ).result
            if got != probe.expected:
                failures.append(BoundaryFailure(probe, got))
    return probes, failures
