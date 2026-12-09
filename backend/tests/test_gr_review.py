"""The GR cross-check (backend/data/gr_review.yaml) is really applied to the 29 real schemes.

These tests make sure the evidence file and the built scheme JSON agree:
- every real scheme has a review entry, and every review entry a scheme;
- every GR document that was read has a SHA-256 (so a reviewer can re-download and compare);
- every correction made from a GR is visible in the built rules, with the GR doc and page;
- the review level, lifecycle and open issues reach the scheme's `verification` block;
- nothing is marked human-reviewed (sign-off is still pending).
"""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.rules.dsl import SchemeDSL, iter_conditions

DATA = Path(__file__).resolve().parents[1] / "data"
REVIEW: dict[str, Any] = yaml.safe_load((DATA / "gr_review.yaml").read_text(encoding="utf-8"))
ALL_REAL: dict[str, SchemeDSL] = {
    p.stem: SchemeDSL.model_validate(json.loads(p.read_text(encoding="utf-8")))
    for p in sorted((DATA / "real_schemes").glob("*.json"))
}
# The GR cross-check covers the MahaDBT schemes (rules first copied from the portal page).
# NSP schemes are quoted from their official guideline PDF directly; see the NSP tests below.
SCHEMES = {sid: s for sid, s in ALL_REAL.items() if s.catalogue.portal != "NSP"}
NSP = {sid: s for sid, s in ALL_REAL.items() if s.catalogue.portal == "NSP"}


def test_every_real_scheme_has_a_review_entry() -> None:
    assert set(REVIEW["schemes"]) == set(SCHEMES)


@pytest.mark.parametrize("doc_id", sorted(REVIEW["documents"]))
def test_documents_have_hash_unless_unavailable(doc_id: str) -> None:
    doc = REVIEW["documents"][doc_id]
    assert doc["url"].startswith("https://mahadbt.maharashtra.gov.in/")
    if doc.get("readability") == "unavailable":
        assert not doc.get("sha256")
    else:
        assert len(doc["sha256"]) == 64


@pytest.mark.parametrize("scheme_id", sorted(SCHEMES))
def test_verification_matches_review(scheme_id: str) -> None:
    entry = REVIEW["schemes"][scheme_id]
    v = SCHEMES[scheme_id].verification
    assert v.review_level == entry["level"]
    assert v.lifecycle == entry.get("lifecycle", "active")
    # "GR cross-checked" only when the review found every critical rule in a readable GR.
    assert v.gr_cross_checked == (entry["level"] == "gr_checked")
    assert v.human_reviewed is False
    # Everything a reviewer could not confirm is carried to the scheme (shown in the UI).
    for issue in entry.get("not_verifiable", []) + entry.get("conflicts", []):
        assert issue in v.open_issues
    if entry["level"] != "portal_only":
        assert v.gr_refs, "a GR-reviewed scheme must list the GR pages that were read"


@pytest.mark.parametrize("scheme_id", sorted(SCHEMES))
def test_gr_refs_point_to_scheme_sources(scheme_id: str) -> None:
    scheme = SCHEMES[scheme_id]
    source_ids = {s.doc_id for s in scheme.sources}
    for ref in scheme.verification.gr_refs:
        assert ref.doc_id in source_ids
        assert ref.pages


def _rule_ids(spec: dict[str, Any]) -> list[str]:
    """Ids of the leaf rules in a correction (a single rule or a nested group)."""
    if "field" in spec:
        return [spec["id"]]
    children = spec.get("all") or spec.get("any") or []
    return [i for child in children for i in _rule_ids(child)]


def _corrections() -> list[tuple[str, dict[str, Any]]]:
    return [
        (sid, c)
        for sid, entry in REVIEW["schemes"].items()
        for c in entry.get("corrections", [])
        if c["action"] in ("add_rule", "replace_rule")
    ]


@pytest.mark.parametrize(("scheme_id", "correction"), _corrections())
def test_rule_corrections_are_applied_with_gr_source(
    scheme_id: str, correction: dict[str, Any]
) -> None:
    conditions = {c.id: c for c in iter_conditions(SCHEMES[scheme_id].criteria)}
    for rule_id in _rule_ids(correction["rule"]):
        assert rule_id in conditions, f"{scheme_id}: correction rule {rule_id} not in criteria"
        source = conditions[rule_id].source
        assert source is not None
        assert source.doc_id.startswith("mahadbt_pdf_"), "a GR correction must cite the GR"
        assert source.page is not None


def test_replaced_rules_are_gone() -> None:
    for scheme_id, correction in _corrections():
        if correction["action"] != "replace_rule":
            continue
        ids = {c.id for c in iter_conditions(SCHEMES[scheme_id].criteria)}
        new_ids = set(_rule_ids(correction["rule"]))
        if correction["target"] not in new_ids:
            assert correction["target"] not in ids, f"{scheme_id}: {correction['target']} kept"


def test_closed_cohort_scheme_needs_the_list_field() -> None:
    # The DMER OPEN/SEBC/EWS scheme was a one-time measure for the 2019-20 cohort.
    scheme = SCHEMES["mh_dmer_open_sebc_ews_affected"]
    assert scheme.verification.lifecycle == "cohort_closed"
    fields = {c.field for c in iter_conditions(scheme.criteria)}
    assert "dmer_2019_affected_list" in fields


@pytest.mark.parametrize("scheme_id", sorted(NSP))
def test_nsp_schemes_quote_their_official_guideline(scheme_id: str) -> None:
    scheme = NSP[scheme_id]
    guide = scheme.sources[0]
    assert guide.url and guide.url.startswith("https://scholarships.gov.in/")
    assert guide.sha256 and len(guide.sha256) == 64
    v = scheme.verification
    assert v.source_kind == "guidelines"
    assert v.human_reviewed is False
    assert v.gr_refs and v.gr_refs[0].doc_id == guide.doc_id
    # Every rule and manual check cites the guideline and a page of it.
    for cond in iter_conditions(scheme.criteria):
        assert cond.source is not None
        assert cond.source.doc_id == guide.doc_id
        assert cond.source.page is not None
    for item in scheme.unmapped_conditions:
        assert item.source is not None and item.source.page is not None
