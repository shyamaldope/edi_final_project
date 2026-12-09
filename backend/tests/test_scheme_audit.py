"""Journey v2 J1: scheme audit, honest review labels, level rules from recorded quotes."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from app.results.service import RulesReview, review_text, rules_review_of
from app.rules.dsl import SchemeDSL
from app.schemes.audit import audit_all
from app.schemes.catalog import REAL_DIR, load_scheme_files
from app.schemes.real_catalogue import comparable, load_real_schemes
from tests.conftest import auth_header, login, make_user

SCHEMES = load_scheme_files(REAL_DIR)
BY_ID = {s.scheme_id: s for s in SCHEMES}
EMPTY = Path(__file__).parent / "no_such_sources_dir"


def _leaf(node: dict[str, Any], rule_id: str) -> dict[str, Any] | None:
    if node.get("id") == rule_id and "field" in node:
        return node
    for key in ("all", "any"):
        for child in node.get(key, []):
            if (found := _leaf(child, rule_id)) is not None:
                return found
    return None


def test_audit_covers_every_published_real_scheme() -> None:
    report = audit_all(SCHEMES, sources_dir=EMPTY, today=date(2026, 12, 9))
    assert len(report.schemes) == 69
    # Every rule and manual check quotes a listed source; no placeholder is left.
    for code in ("rule_without_quote", "quote_source_unknown", "todo_verify"):
        assert code not in report.counts, code
    # Honest status: nobody has signed off yet, and no source text is stored in the repo.
    assert report.counts["not_reviewed"] == 69
    assert report.counts["source_text_missing"] == 69 and report.sources_checked == 0
    # 23 schemes had no level rule; 4 got one from a recorded quote (see LEVEL_RULES).
    assert report.counts["no_level_condition"] == 19
    assert report.counts["mahadbt_2_0_not_compared"] == 50


def test_synthetic_schemes_are_not_audited() -> None:
    fake = BY_ID["mh_tdd_freeship_st"].model_copy(update={"synthetic": True})
    assert audit_all([fake], sources_dir=EMPTY).schemes == []


def test_quotes_are_compared_with_stored_source_text(tmp_path: Path) -> None:
    scheme = BY_ID["in_nsp_aicte_pragati_degree"]
    doc_id = scheme.sources[0].doc_id
    quotes = {
        leaf["source"]["quote"]
        for leaf in [*_all_leaves(scheme), *_manual(scheme)]
        if leaf["source"]["doc_id"] == doc_id
    }
    # The stored text holds every quote (with different spacing and case): no finding.
    (tmp_path / f"{doc_id}.txt").write_text("  ".join(q.upper() for q in quotes), encoding="utf-8")
    audit = audit_all([scheme], sources_dir=tmp_path).schemes[0]
    assert "quote_not_in_source" not in {f.code for f in audit.findings}
    # A source text that does not contain the quotes: every quote is listed.
    (tmp_path / f"{doc_id}.txt").write_text("unrelated text", encoding="utf-8")
    audit = audit_all([scheme], sources_dir=tmp_path).schemes[0]
    missing = [f for f in audit.findings if f.code == "quote_not_in_source"]
    assert len(missing) == len(_all_leaves(scheme)) + len(_manual(scheme))
    assert all(f.severity == "high" for f in missing)


def _all_leaves(scheme: SchemeDSL) -> list[dict[str, Any]]:
    from app.schemes.audit import _leaves

    return _leaves(scheme.model_dump(mode="json")["criteria"])


def _manual(scheme: SchemeDSL) -> list[dict[str, Any]]:
    return [m.model_dump(mode="json") for m in scheme.unmapped_conditions]


@pytest.mark.parametrize(
    ("scheme_id", "source_rule", "op"),
    [
        ("mh_minority_professional_mcaer", "professional", "in"),
        ("mh_sjsa_freeship_sc", "ssc", "not_in"),
        ("mh_sjsa_goi_post_matric_sc", "ssc", "not_in"),
        ("mh_tdd_goi_post_matric_st", "ssc", "not_in"),
    ],
)
def test_level_rules_reuse_an_exact_recorded_quote(
    scheme_id: str, source_rule: str, op: str
) -> None:
    criteria = BY_ID[scheme_id].model_dump(mode="json")["criteria"]
    level, source = _leaf(criteria, "level"), _leaf(criteria, source_rule)
    assert level is not None and source is not None
    assert level["field"] == "course_level" and level["op"] == op
    assert level["source"] == source["source"]  # same document, page and quote


def test_a_school_student_is_not_eligible_for_a_post_matric_scheme() -> None:
    from app.rules.engine import evaluate_scheme as evaluate
    from app.rules.profile import Profile, ProfileValue, ValueSource

    typed = ValueSource(method="typed", trust="low")
    profile = Profile(
        values={
            name: ProfileValue(value=value, source=typed)
            for name, value in {
                "course_level": "ssc",
                "category": "SC",
                "annual_family_income": 100000,
                "domicile_state": "MH",
            }.items()
        }
    )
    result = evaluate(BY_ID["mh_sjsa_goi_post_matric_sc"], profile, date(2026, 12, 9))
    assert result.status == "NOT_ELIGIBLE"


def test_review_label_is_honest() -> None:
    scheme = BY_ID["mh_dhe_shahu_fee_ebc"]
    assert rules_review_of(scheme) == RulesReview()
    assert review_text(rules_review_of(scheme)) == "Rules not yet reviewed by a person"
    signed = scheme.model_copy(deep=True)
    signed.verification.reviewed_by = "S. Dope"
    signed.verification.reviewed_on = date(2026, 12, 15)
    assert review_text(rules_review_of(signed)) == "Rules reviewed by S. Dope on 2026-12-15"
    # A name without a date (or a date without a name) is not a sign-off.
    half = scheme.model_copy(deep=True)
    half.verification.reviewed_by = "S. Dope"
    assert review_text(rules_review_of(half)) == "Rules not yet reviewed by a person"


def test_empty_review_fields_do_not_create_new_scheme_versions() -> None:
    dump = BY_ID["mh_dhe_shahu_fee_ebc"].model_dump(mode="json", by_alias=True)
    stored = {**dump, "verification": dict(dump["verification"])}
    del stored["verification"]["reviewed_by"], stored["verification"]["reviewed_on"]
    assert comparable(stored) == comparable(dump)  # old rows equal the new, empty fields
    signed = {**dump, "verification": {**dump["verification"], "reviewed_by": "S. Dope"}}
    assert comparable(signed) != comparable(dump)  # a real sign-off is a change


def test_admin_audit_endpoint_and_results_label(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    db.commit()
    make_user(db, Role.SUPER_ADMIN)
    admin = auth_header(login(client, "super_admin@example.test"))
    r = client.get("/api/admin/scheme-audit", headers=admin)
    assert r.status_code == 200
    assert len(r.json()["schemes"]) == 69 and r.json()["counts"]["no_level_condition"] == 19

    make_user(db, Role.STUDENT)
    student = auth_header(login(client, "student@example.test"))
    assert client.get("/api/admin/scheme-audit", headers=student).status_code == 403
    data = client.get("/api/results", headers=student).json()
    assert data["rules_review"]["mh_dhe_shahu_fee_ebc"] == {
        "reviewed_by": None,
        "reviewed_on": None,
    }
    report = client.get("/api/results/report.pdf", headers=student)
    assert report.status_code == 200


def test_pdf_report_carries_the_review_label(client: TestClient, db: Session) -> None:
    from app.results.report import report_html
    from app.results.service import student_results

    load_real_schemes(db)
    db.commit()
    user = make_user(db, Role.STUDENT)
    results = student_results(db, user.id, date(2026, 12, 9))
    html = report_html(results, "Test student")
    assert html.count("Rules not yet reviewed by a person") == len(results.results)
    assert "Pre-check only. Final verification by the government authority." in html
