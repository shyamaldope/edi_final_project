"""Comparable keys for rules, shared by validation (layer 5), diffs and evaluation.

Two rules are "the same" if field, operator, value and negation match. Lists are
compared as sets and `in [x]` equals `== x`, so harmless wording differences in an
extraction do not look like disagreements.
"""

from typing import Any

from app.rules.dsl import AllGroup, AnyGroup, Condition, NotGroup

RuleKey = tuple[str, str, Any, bool]  # (field, op, value, negated)


def _norm_value(value: Any) -> Any:
    if isinstance(value, list):
        return frozenset(_norm_value(v) for v in value)
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    return str(value).lower()


def rule_key(field: str, op: str, value: Any, negated: bool) -> RuleKey:
    if op in ("in", "not_in") and isinstance(value, list) and len(value) == 1:
        op, value = ("==" if op == "in" else "!="), value[0]
    if op == "between" and isinstance(value, list):
        return field, op, tuple(float(v) for v in value), negated
    return field, op, _norm_value(value), negated


def keyed_conditions(node: Any, negated: bool = False) -> list[tuple[Condition, RuleKey]]:
    """Every leaf condition with its key (negation inherited from `not` groups)."""
    if isinstance(node, Condition):
        return [(node, rule_key(node.field, node.op, node.value, negated))]
    if isinstance(node, NotGroup):
        return keyed_conditions(node.not_, not negated)
    children = (
        node.all if isinstance(node, AllGroup) else node.any if isinstance(node, AnyGroup) else []
    )
    return [pair for child in children for pair in keyed_conditions(child, negated)]


def gold_keys(node: Any) -> list[RuleKey]:
    return [key for _, key in keyed_conditions(node)]
