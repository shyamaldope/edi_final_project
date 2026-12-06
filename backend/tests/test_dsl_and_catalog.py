"""DSL validation, field registry, scheme files, TODO check, boundary tests, versioning."""

import json
from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.rules.boundary import probes_for, run_boundary_tests
from app.rules.dsl import TODO, Condition, SchemeDSL, iter_conditions
from app.rules.registry import load_registry
from app.rules.todo_check import find_todos
from app.schemes.catalog import DATA_DIR, GOLD_DIR, SYNTHETIC_DIR, load_scheme_files
from app.schemes.versioning import (
    PublishError,
    create_version,
    publish,
    published_schemes,
    rollback,
)

SYNTHETIC = load_scheme_files(SYNTHETIC_DIR)
GOLD = load_scheme_files(GOLD_DIR)


def test_condition_value_shapes() -> None:
    with pytest.raises(ValidationError):
        Condition(id="r", field="category", op="in", value="SC")  # needs a list
    with pytest.raises(ValidationError):
        Condition(id="r", field="x", op="between", value=[1])
    with pytest.raises(ValidationError):
        Condition(id="r", field="x", op="exists", value=3)
    with pytest.raises(ValidationError):
        Condition(id="r", field="x", op="~=", value=3)  # type: ignore[arg-type]
    assert Condition(id="r", field="x", op="in", value=TODO).value == TODO


def test_unknown_keys_rejected() -> None:
    with pytest.raises(ValidationError):
        Condition.model_validate({"id": "r", "field": "x", "op": "==", "value": 1, "extra": 1})


def test_registry_loads_and_types() -> None:
    reg = load_registry()
    income = reg.get("annual_family_income")
    assert income is not None and income.is_numeric and income.unit == "INR"
    assert income.accepts(250000) and not income.accepts("250000") and not income.accepts(True)
    assert reg.get("category") is not None and reg.get("category").accepts("SC")  # type: ignore[union-attr]
    assert not reg.get("category").accepts("XYZ")  # type: ignore[union-attr]
    assert "annual_family_income" in reg.fields_for_document("income_certificate")


def test_synthetic_schemes_are_valid_and_labelled() -> None:
    assert len(SYNTHETIC) == 8
    reg = load_registry()
    for s in SYNTHETIC:
        assert s.synthetic and "(SYNTHETIC)" in s.name.en
        assert find_todos(s) == []
        for cond in iter_conditions(s.criteria):
            spec = reg.get(cond.field)
            assert spec is not None, f"{s.scheme_id}: {cond.field} not in registry"
            values = cond.value if isinstance(cond.value, list) else [cond.value]
            for v in values:
                assert spec.accepts(v), f"{s.scheme_id}.{cond.id}: {v!r} wrong type"


def test_every_synthetic_rule_quote_is_in_its_gr() -> None:
    for s in SYNTHETIC:
        gr = json.loads((DATA_DIR / "synthetic_grs" / f"gr_{s.scheme_id}.json").read_text("utf-8"))
        for cond in iter_conditions(s.criteria):
            assert cond.source is not None
            page_text = " ".join(gr["pages"][cond.source.page - 1])  # type: ignore[operator]
            assert cond.source.quote in page_text


def test_gold_schemes_have_todos_and_are_not_synthetic() -> None:
    assert len(GOLD) == 2
    for s in GOLD:
        assert not s.synthetic
        assert find_todos(s), f"{s.scheme_id} should still contain TODO_VERIFY_FROM_GR"


def test_find_todos_paths() -> None:
    todos = find_todos(GOLD[0])
    assert "criteria.all[1].value" in todos
    assert "benefit.amount" in todos


def test_boundary_probes_for_income_rule() -> None:
    cond = Condition(id="r2", field="annual_family_income", op="<=", value=250000)
    probes = probes_for(cond, load_registry())
    assert [(p.value, p.expected) for p in probes] == [
        (249999, "pass"),
        (250000, "pass"),
        (250001, "fail"),
    ]


def test_boundary_probes_between_and_float() -> None:
    cond = Condition(id="r", field="previous_marks_percentage", op="between", value=[75, 100])
    got = [(p.value, p.expected) for p in probes_for(cond, load_registry())]
    assert got[:3] == [(74.5, "fail"), (75.0, "pass"), (75.5, "pass")]
    assert got[3:] == [(99.5, "pass"), (100.0, "pass"), (100.5, "fail")]


def test_boundary_tests_pass_for_all_synthetic_schemes() -> None:
    total = 0
    for s in SYNTHETIC:
        probes, failures = run_boundary_tests(s, date(2026, 12, 6))
        total += len(probes)
        assert failures == [], f"{s.scheme_id}: {failures}"
    assert total >= 30


# ---------------------------------------------------------------- versioning (DB)


def test_publish_refuses_todo_values(db: Session) -> None:
    row = create_version(db, GOLD[0])
    with pytest.raises(PublishError, match="unverified"):
        publish(db, row, None, "tester")


def test_publish_archives_previous_and_rollback(db: Session) -> None:
    base: SchemeDSL = SYNTHETIC[0]
    v1 = publish(db, create_version(db, base), None, "tester")
    changed = base.model_copy(update={"official_link": "https://example.test/v2"})
    v2 = publish(db, create_version(db, changed), None, "tester")
    db.commit()
    assert (v1.status, v2.status, v2.version) == ("archived", "published", 2)
    assert [s.official_link for s in published_schemes(db)] == ["https://example.test/v2"]

    v3 = rollback(db, base.scheme_id, 1, None, "tester")
    db.commit()
    assert v3.version == 3 and v3.status == "published"
    assert published_schemes(db)[0].official_link is None
    assert published_schemes(db)[0].reviewed_by == "tester"
