"""Generate backend/eval/corrupted_rules.jsonl (SPEC §13 dataset `corrupted_rules/`).

Each line is one synthetic scheme with exactly ONE planted mistake, of a type an
LLM extractor could make (wrong number, flipped operator, invented quote, ...).
Ground truth = which rule is bad and how. The validation evaluation then measures
which of the 7 layers catch each mistake type.

    python scripts/generate_corrupted_rules.py
"""

import copy
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCHEMES = ROOT / "backend" / "data" / "synthetic_schemes"
OUT = ROOT / "backend" / "eval" / "corrupted_rules.jsonl"

Node = dict[str, Any]
RANGES = {"annual_family_income": 100_000_000, "previous_marks_percentage": 100,
          "disability_percentage": 100, "age": 100, "course_year": 6}  # fmt: skip
SWAP = {"previous_marks_percentage": "disability_percentage",
        "disability_percentage": "previous_marks_percentage"}  # fmt: skip
ENUM_OTHER = {"category": "OBC", "gender": "male", "domicile_state": "OTHER",
              "course_level": "pg", "course_stream": "medical", "admission_type": "cap",
              "institution_type": "private"}  # fmt: skip
FAKE_QUOTE = "The applicant must hold a valid passport issued by the Republic of India."


def walk(node: Node, parent: list[Node] | None = None) -> Iterator[tuple[Node, list[Node] | None]]:
    yield node, parent
    for key in ("all", "any"):
        for child in node.get(key, []):
            yield from walk(child, node[key])
    if "not" in node:
        yield from walk(node["not"], None)


def is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def conditions(scheme: Node) -> list[Node]:
    return [n for n, _ in walk(scheme["criteria"]) if "field" in n]


# Each corruption: (scheme copy, rule) -> bad rule id, or None if it does not apply.
Corruption = Callable[[Node, Node], str | None]


def value_x10(s: Node, r: Node) -> str | None:
    if r["op"] == "between" or not is_number(r["value"]):
        return None
    r["value"] = r["value"] * 10
    return str(r["id"])


def value_off_by_one(s: Node, r: Node) -> str | None:
    if r["op"] == "between" or not is_number(r["value"]):
        return None
    r["value"] = r["value"] + 1
    return str(r["id"])


def op_flip(s: Node, r: Node) -> str | None:
    flips = {"<=": ">=", ">=": "<=", "<": ">", ">": "<", "==": "!=", "in": "not_in"}
    if r["op"] not in flips:
        return None
    r["op"] = flips[r["op"]]
    return str(r["id"])


def unknown_field(s: Node, r: Node) -> str | None:
    r["field"] = r["field"] + "_extra"
    return str(r["id"])


def invalid_enum(s: Node, r: Node) -> str | None:
    if r["field"] not in ENUM_OTHER:
        return None
    r["value"] = ["UNKNOWN_VALUE"] if isinstance(r["value"], list) else "UNKNOWN_VALUE"
    return str(r["id"])


def other_enum_value(s: Node, r: Node) -> str | None:
    """A valid value, but not the one the GR states (e.g. SC -> OBC)."""
    other = ENUM_OTHER.get(r["field"])
    current = r["value"] if isinstance(r["value"], list) else [r["value"]]
    if other is None or other in current:
        return None
    r["value"] = [other] if isinstance(r["value"], list) else other
    return str(r["id"])


def out_of_range(s: Node, r: Node) -> str | None:
    if r["field"] not in RANGES or r["op"] == "between" or not is_number(r["value"]):
        return None
    r["value"] = RANGES[r["field"]] * 3
    return str(r["id"])


def fabricated_quote(s: Node, r: Node) -> str | None:
    r["source"] = {**r["source"], "quote": FAKE_QUOTE}
    return str(r["id"])


def wrong_field(s: Node, r: Node) -> str | None:
    if r["field"] not in SWAP:
        return None
    r["field"] = SWAP[r["field"]]
    return str(r["id"])


def between_reversed(s: Node, r: Node) -> str | None:
    if r["op"] != "between":
        return None
    r["value"] = list(reversed(r["value"]))
    return str(r["id"])


def bad_shape(s: Node, r: Node) -> str | None:
    if r["op"] not in ("in", "between"):
        return None
    r["value"] = r["value"][0]  # "in"/"between" with a single value
    return str(r["id"])


def duplicate(s: Node, r: Node) -> str | None:
    s["criteria"]["all"].append({**copy.deepcopy(r), "id": "rdup"})
    return "rdup"


def contradiction(s: Node, r: Node) -> str | None:
    if r["op"] in ("<=", "<") and is_number(r["value"]):
        new = {**copy.deepcopy(r), "id": "rcon", "op": ">=", "value": r["value"] * 2}
    elif r["op"] in (">=", ">") and is_number(r["value"]) and r["value"] > 1:
        new = {**copy.deepcopy(r), "id": "rcon", "op": "<=", "value": r["value"] // 2}
    elif r["op"] == "==" and r["field"] in ENUM_OTHER and r["value"] != ENUM_OTHER[r["field"]]:
        new = {**copy.deepcopy(r), "id": "rcon", "value": ENUM_OTHER[r["field"]]}
    else:
        return None
    s["criteria"]["all"].append(new)
    return "rcon"


def dropped_negation(s: Node, r: Node) -> str | None:
    for node, parent in walk(s["criteria"]):
        if parent is not None and node.get("not", {}).get("id") == r["id"]:
            parent[parent.index(node)] = node["not"]
            return str(r["id"])
    return None


CORRUPTIONS: list[Corruption] = [
    value_x10, value_off_by_one, op_flip, unknown_field, invalid_enum, other_enum_value,
    out_of_range, fabricated_quote, wrong_field, between_reversed, bad_shape, duplicate,
    contradiction, dropped_negation,
]  # fmt: skip


def main() -> None:
    rows = []
    for path in sorted(SCHEMES.glob("*.json")):
        original = json.loads(path.read_text("utf-8"))
        for rule in conditions(original):
            for corrupt in CORRUPTIONS:
                scheme = copy.deepcopy(original)
                target = next(c for c in conditions(scheme) if c["id"] == rule["id"])
                bad = corrupt(scheme, target)
                if bad is None:
                    continue
                rows.append({"id": f"c{len(rows):03d}", "scheme_id": original["scheme_id"],
                             "corruption": corrupt.__name__, "bad_rule_id": bad,
                             "scheme": scheme})  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Wrote {len(rows)} corrupted schemes to {OUT}")


if __name__ == "__main__":
    main()
