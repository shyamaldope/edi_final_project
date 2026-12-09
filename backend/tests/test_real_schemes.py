"""The REAL Maharashtra schemes (backend/data/real_schemes/): source checks, the
reference persona set, generated boundary tests, inventory consistency and safe loading.

These tests prove the engine applies the encoded rules exactly. They do NOT prove the
encoded rules match the government's intent: that is what the quotes, the reference set
review and the GR cross-check are for (see docs/research/ACCURACY_REPORT.md).
"""

from datetime import date
from typing import Any

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import SchemeVersion
from app.rules.boundary import run_boundary_tests
from app.rules.dsl import iter_conditions
from app.rules.engine import evaluate_scheme
from app.rules.profile import Profile
from app.rules.todo_check import find_todos
from app.schemes.catalog import (
    DATA_DIR,
    INVENTORY_PATH,
    REAL_DIR,
    SYNTHETIC_DIR,
    load_scheme_files,
)
from app.schemes.real_catalogue import load_real_schemes
from app.schemes.versioning import (
    PublishError,
    create_version,
    publish,
    published_schemes,
)
from app.validation.layers import validate_scheme

REAL = load_scheme_files(REAL_DIR)
BY_ID = {s.scheme_id: s for s in REAL}
CASES = yaml.safe_load((DATA_DIR / "real_scheme_cases.yaml").read_text(encoding="utf-8"))
AS_OF = date(2026, 12, 6)
OFFICIAL_HOSTS = ("https://mahadbt.maharashtra.gov.in/", "https://scholarships.gov.in/")


def test_there_are_real_schemes_and_none_is_synthetic() -> None:
    assert len(REAL) >= 20
    assert all(not s.synthetic for s in REAL)


@pytest.mark.parametrize("scheme", REAL, ids=lambda s: s.scheme_id)
def test_every_rule_traces_to_an_official_source(scheme: Any) -> None:
    assert scheme.verification.status == "verified"
    assert scheme.verification.last_verified is not None
    assert find_todos(scheme) == []
    assert scheme.sources and all(
        s.url and s.url.startswith(OFFICIAL_HOSTS) for s in scheme.sources
    )
    assert scheme.official_link and scheme.official_link.startswith(OFFICIAL_HOSTS)
    doc_ids = {s.doc_id for s in scheme.sources}
    for cond in iter_conditions(scheme.criteria):
        assert cond.source is not None, cond.id
        assert len(cond.source.quote) > 10, cond.id  # an exact sentence, not a label
        assert cond.source.doc_id in doc_ids, cond.id


@pytest.mark.parametrize("scheme", REAL, ids=lambda s: s.scheme_id)
def test_real_schemes_pass_validation_without_errors(scheme: Any) -> None:
    report = validate_scheme(scheme.model_dump(mode="json", by_alias=True), as_of=AS_OF)
    errors = [f for f in report.flags if f.severity == "error"]
    assert errors == [], errors


@pytest.mark.parametrize("scheme", REAL, ids=lambda s: s.scheme_id)
def test_generated_boundary_tests(scheme: Any) -> None:
    """Automatic tests: each numeric limit probed just below, at and just above."""
    probes, failures = run_boundary_tests(scheme, AS_OF)
    assert failures == [], failures


def _persona_profile(persona: dict[str, Any]) -> Profile:
    values = {**CASES["base"], **persona["profile"]}
    for name in persona.get("drop", []):
        values.pop(name, None)
    return Profile.from_plain(values)


PERSONA_EXPECTATIONS = [
    (p["id"], scheme_id, exp["outcome"])
    for p in CASES["personas"]
    for scheme_id, exp in p["expect"].items()
]


def test_persona_ids_are_unique() -> None:
    # A duplicate id would make test_reference_personas silently check the wrong persona.
    ids = [p["id"] for p in CASES["personas"]]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(("persona_id", "scheme_id", "outcome"), PERSONA_EXPECTATIONS)
def test_reference_personas(persona_id: str, scheme_id: str, outcome: str) -> None:
    persona = next(p for p in CASES["personas"] if p["id"] == persona_id)
    result = evaluate_scheme(BY_ID[scheme_id], _persona_profile(persona), AS_OF)
    assert result.trace.result == outcome, (persona["title"], scheme_id, result.failed_rules)


def test_reference_set_covers_every_real_scheme_and_all_outcomes() -> None:
    covered = {s for _, s, _ in PERSONA_EXPECTATIONS}
    assert covered == set(BY_ID), set(BY_ID) - covered
    assert {o for _, _, o in PERSONA_EXPECTATIONS} == {"pass", "fail", "unknown"}


def test_missing_value_is_never_treated_as_satisfied() -> None:
    """An empty profile can never be shown as eligible for any real scheme."""
    for scheme in REAL:
        result = evaluate_scheme(scheme, Profile.from_plain({}), AS_OF)
        assert result.trace.result != "pass", scheme.scheme_id
        assert result.status in ("CANNOT_DECIDE", "NOT_ELIGIBLE")


def test_inventory_matches_the_encoded_schemes() -> None:
    inventory = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))
    verified = {e["scheme_id"] for e in inventory["schemes"] if e["status"] == "verified"}
    assert verified == set(BY_ID)
    keys = [e["key"] for e in inventory["schemes"]]
    assert len(keys) == len(set(keys))
    for entry in inventory["schemes"]:
        assert entry["status"] in {"verified", "awaiting_source", "incomplete", "out_of_scope"}
        if entry["status"] != "out_of_scope":
            assert entry["url"].startswith(OFFICIAL_HOSTS), entry["key"]


# ---------------------------------------------------------------- loading (DB)


def test_loading_is_idempotent_and_changes_make_a_new_version(db: Session) -> None:
    first = load_real_schemes(db)
    assert len(first.published) == len(REAL)
    again = load_real_schemes(db)
    assert again.published == [] and len(again.unchanged) == len(REAL)

    changed = REAL[0].model_copy(update={"official_link": REAL[0].official_link + "&changed=1"})
    third = load_real_schemes(db, [changed])
    assert third.published == [REAL[0].scheme_id]
    versions = db.scalars(
        select(SchemeVersion)
        .join(SchemeVersion.scheme)
        .where(SchemeVersion.dsl["scheme_id"].as_string() == REAL[0].scheme_id)
    ).all()
    statuses = sorted(v.status for v in versions)
    assert statuses == ["archived", "published"]  # the old version is kept, not overwritten


def test_publish_refuses_a_real_scheme_that_is_not_verified(db: Session) -> None:
    unverified = REAL[0].model_copy(
        update={
            "verification": REAL[0].verification.model_copy(update={"status": "awaiting_source"})
        }
    )
    with pytest.raises(PublishError, match="not verified"):
        publish(db, create_version(db, unverified), None, "tester")


def test_synthetic_schemes_are_hidden_unless_enabled(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    synthetic = load_scheme_files(SYNTHETIC_DIR)[0]
    publish(db, create_version(db, synthetic), None, "tester")
    load_real_schemes(db, REAL[:1])
    monkeypatch.setattr(get_settings(), "include_synthetic_schemes", False)
    assert [s.scheme_id for s in published_schemes(db)] == [REAL[0].scheme_id]
    monkeypatch.setattr(get_settings(), "include_synthetic_schemes", True)
    assert {s.scheme_id for s in published_schemes(db)} == {REAL[0].scheme_id, synthetic.scheme_id}


def test_catalogue_levels_cover_the_levels_each_rule_allows() -> None:
    """A scheme's catalogue education levels decide which students are asked its questions
    (relevance). If a rule allows a level the catalogue leaves out, an eligible student is
    hidden as "for another level" (found 2026-12-09: Vidyaniketan, GR allows PG). When the
    two official sources differ, the GR wins (owner decision) and the build script aligns
    the catalogue with a GR correction."""
    from app.rules.dsl import AllGroup, AnyGroup, Condition, NotGroup

    def course_level_rules(node: object) -> list[Condition]:
        if isinstance(node, Condition):
            return [node] if node.field == "course_level" and node.op in ("in", "==") else []
        if isinstance(node, AllGroup):
            return [c for kid in node.all for c in course_level_rules(kid)]
        if isinstance(node, AnyGroup):
            return [c for kid in node.any for c in course_level_rules(kid)]
        if isinstance(node, NotGroup):
            return []  # a negated level rule excludes levels; it never widens them
        return []

    gaps = []
    for scheme in load_scheme_files(REAL_DIR):
        levels = set(scheme.catalogue.education_levels or [])
        if not levels:  # empty = any level
            continue
        for rule in course_level_rules(scheme.criteria):
            allowed = set(rule.value if isinstance(rule.value, list) else [rule.value])
            if not allowed <= levels:
                gaps.append((scheme.scheme_id, rule.id, sorted(allowed - levels)))
    assert gaps == []
