"""Diff two versions of a scheme (SPEC F15 change detection).

Rules are matched by their key (field, op, value, negation). What is left over is
paired by field: same field on both sides = "changed" (e.g. income limit 2.5L -> 3L),
otherwise "added" or "removed". Documents and the benefit amount are compared too.
"""

from typing import Any

from app.rules.dsl import Condition, SchemeDSL
from app.validation.keys import keyed_conditions


def _describe(cond: Condition, negated: bool) -> dict[str, Any]:
    return {
        "rule_id": cond.id,
        "field": cond.field,
        "op": cond.op,
        "value": cond.value,
        "negated": negated,
        "quote": cond.source.quote if cond.source else None,
        "page": cond.source.page if cond.source else None,
    }


def diff_dsl(old: SchemeDSL | None, new: SchemeDSL) -> dict[str, Any]:
    new_pairs = keyed_conditions(new.criteria)
    if old is None:
        return {
            "first_version": True,
            "added": [_describe(c, k[3]) for c, k in new_pairs],
            "removed": [],
            "changed": [],
            "unchanged": 0,
            "documents_added": [d.type for d in new.required_documents],
            "documents_removed": [],
            "benefit": None,
        }
    old_pairs = keyed_conditions(old.criteria)
    old_left = list(old_pairs)
    new_left = []
    unchanged = 0
    for cond, key in new_pairs:
        match = next((p for p in old_left if p[1] == key), None)
        if match:
            old_left.remove(match)
            unchanged += 1
        else:
            new_left.append((cond, key))

    changed, added = [], []
    for cond, key in new_left:
        partner = next((p for p in old_left if p[1][0] == key[0] and p[1][3] == key[3]), None)
        if partner:
            old_left.remove(partner)
            changed.append(
                {
                    "field": key[0],
                    "old": _describe(partner[0], key[3]),
                    "new": _describe(cond, key[3]),
                }
            )
        else:
            added.append(_describe(cond, key[3]))
    removed = [_describe(c, k[3]) for c, k in old_left]

    old_docs = {d.type for d in old.required_documents}
    new_docs = {d.type for d in new.required_documents}
    benefit = None
    if old.benefit.amount != new.benefit.amount:
        benefit = {"old": old.benefit.amount, "new": new.benefit.amount}
    return {
        "first_version": False,
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
        "documents_added": sorted(new_docs - old_docs),
        "documents_removed": sorted(old_docs - new_docs),
        "benefit": benefit,
    }


def has_changes(diff: dict[str, Any]) -> bool:
    keys = ("added", "removed", "changed", "documents_added", "documents_removed")
    return any(diff.get(k) for k in keys) or diff.get("benefit") is not None
