"""Phase 3: the 7 validation layers, confidence and scheme diffs."""

import copy
import json
from typing import Any

import pytest

from app.review.diff import diff_dsl, has_changes
from app.rules.dsl import SchemeDSL
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR
from app.validation.keys import rule_key
from app.validation.layers import LAYERS, validate_scheme


def scheme(name: str = "syn_hostel_allowance") -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SYNTHETIC_DIR / f"{name}.json").read_text("utf-8"))
    return data


def gr_text(name: str = "syn_hostel_allowance") -> str:
    gr = json.loads((DATA_DIR / "synthetic_grs" / f"gr_{name}.json").read_text("utf-8"))
    return "\n".join(line for page in gr["pages"] for line in page)


def rule(data: dict[str, Any], rule_id: str) -> dict[str, Any]:
    def walk(node: dict[str, Any]) -> dict[str, Any] | None:
        if node.get("id") == rule_id and "field" in node:
            return node
        for child in node.get("all", []) + node.get("any", []):
            if found := walk(child):
                return found
        return walk(node["not"]) if "not" in node else None

    found = walk(data["criteria"])
    assert found is not None
    return found


def flags_for(data: dict[str, Any], rule_id: str, **kw: Any) -> list[tuple[str, str]]:
    report = validate_scheme(data, source_text=gr_text(data["scheme_id"]), **kw)
    return [(f.layer, f.severity) for f in report.flags if f.rule_id == rule_id]


@pytest.mark.parametrize("path", sorted(SYNTHETIC_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_clean_synthetic_schemes_have_no_errors(path: Any) -> None:
    data = json.loads(path.read_text("utf-8"))
    report = validate_scheme(data, source_text=gr_text(data["scheme_id"]))
    assert report.errors == []
    assert report.passed and report.scheme_confidence > 0.5


def test_layer1_schema_names_the_bad_rule() -> None:
    data = scheme()
    rule(data, "r3")["value"] = "SC"  # "in" needs a list
    report = validate_scheme(data)
    assert report.dsl is None and report.scheme_confidence == 0.0
    assert [(f.layer, f.rule_id) for f in report.flags] == [("schema", "r3")]


def test_layer2_registry_unknown_field_and_bad_enum() -> None:
    data = scheme()
    rule(data, "r1")["field"] = "lives_in_hostel"
    rule(data, "r3")["value"] = ["SC", "MARTIAN"]
    report = validate_scheme(data)
    assert {(f.layer, f.rule_id, f.severity) for f in report.flags} >= {
        ("registry", "r1", "error"),
        ("registry", "r3", "error"),
    }


def test_layer2_numeric_operator_on_enum_field() -> None:
    data = scheme()
    rule(data, "r4").update(op=">=", value=5)
    assert ("registry", "error") in flags_for(data, "r4")


def test_layer3_sanity_range_and_reversed_between() -> None:
    data = scheme("syn_first_year_merit")
    rule(data, "r2")["value"] = [100, 75]
    assert ("sanity", "error") in flags_for(data, "r2")
    data = scheme()
    rule(data, "r2")["value"] = 600_000_000
    assert ("sanity", "error") in flags_for(data, "r2")


def test_layer4_grounding() -> None:
    data = scheme()
    rule(data, "r2")["value"] = 650000  # number not written in the quote -> error
    assert ("grounding", "error") in flags_for(data, "r2")
    data = scheme()
    rule(data, "r1")["source"]["quote"] = "The student must own a car."
    assert ("grounding", "error") in flags_for(data, "r1")
    data = scheme()
    rule(data, "r3")["value"] = ["SC", "ST", "OBC"]  # OBC not in the quote -> warning
    assert ("grounding", "warn") in flags_for(data, "r3")
    data = scheme()
    del rule(data, "r1")["source"]
    assert ("grounding", "error") in flags_for(data, "r1")


def test_indian_number_format_is_grounded() -> None:
    data = scheme()  # quote says "Rs. 6,00,000", value is 600000
    assert flags_for(data, "r2") == []


def test_layer5_consistency_with_second_extraction() -> None:
    data = scheme()
    second = [
        rule_key("is_hosteller", "==", True, False),
        rule_key("annual_family_income", "<=", 500000, False),
    ]
    report = validate_scheme(data, second_extraction=second)
    by_rule = {(f.rule_id, f.layer) for f in report.flags}
    assert ("r2", "consistency") in by_rule  # 600000 vs 500000
    assert ("r1", "consistency") not in by_rule  # agrees
    assert any(f.rule_id == "scheme" and "not in this draft" in f.message for f in report.flags)


def test_layer6_logic_duplicate_contradiction_empty() -> None:
    data = scheme()
    data["criteria"]["all"].append({**copy.deepcopy(rule(data, "r2")), "id": "rdup"})
    assert ("logic", "error") in flags_for(data, "rdup")
    data = scheme()
    extra = {**copy.deepcopy(rule(data, "r2")), "id": "rcon", "op": ">=", "value": 700000}
    data["criteria"]["all"].append(extra)
    assert ("logic", "error") in flags_for(data, "rcon")
    data = scheme()
    data["criteria"] = {"id": "root", "all": []}
    report = validate_scheme(data)
    assert any(f.message == "the scheme has no criteria" for f in report.errors)


def test_confidence_and_layer_selection() -> None:
    data = scheme()
    rule(data, "r2")["value"] = 650000
    report = validate_scheme(data, source_text=gr_text())
    assert report.rule_confidence["r2"] == 0.0 and report.rule_confidence["r1"] == 1.0
    assert report.scheme_confidence == 0.0
    without = validate_scheme(
        data, source_text=gr_text(), layers=tuple(x for x in LAYERS if x != "grounding")
    )
    assert without.passed  # only grounding could see this mistake


def test_diff_detects_changed_added_removed() -> None:
    old = SchemeDSL.model_validate(scheme())
    new_data = scheme()
    rule(new_data, "r2")["value"] = 700000
    new_data["criteria"]["all"] = [n for n in new_data["criteria"]["all"] if n.get("id") != "r1"]
    new_data["required_documents"].append({"type": "aadhaar"})
    new_data["benefit"]["amount"] = 12000
    diff = diff_dsl(old, SchemeDSL.model_validate(new_data))
    assert [c["field"] for c in diff["changed"]] == ["annual_family_income"]
    change = diff["changed"][0]
    assert (change["old"]["value"], change["new"]["value"]) == (600000, 700000)
    assert [r["field"] for r in diff["removed"]] == ["is_hosteller"]
    assert diff["documents_added"] == ["aadhaar"]
    assert diff["benefit"] == {"old": 10000, "new": 12000}
    assert has_changes(diff)
    assert not has_changes(diff_dsl(old, old))
