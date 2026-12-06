"""Evaluations used as regression tests: if a number drops, a test fails."""

from app.evaluation import engine_eval


def test_engine_matches_oracle_on_profiles_jsonl() -> None:
    result = engine_eval.run()
    assert result.data["pairs"] == 800
    assert result.data["accuracy"] == 1.0, result.data["mismatches"][:5]
    assert result.data["false_positives"] == 0


def test_extraction_pipeline_quality_on_synthetic_grs() -> None:
    from app.evaluation import extraction_eval

    result = extraction_eval.run()
    digital = result.data["variants"]["digital"]
    assert digital["grs"] == 8
    assert digital["f1"] >= 0.9
    assert digital["hallucinated_quotes"] == 0
    assert digital["doc_f1"] == 1.0


def test_validation_catches_planted_mistakes() -> None:
    from app.evaluation import validation_eval

    result = validation_eval.run()
    assert result.data["n"] >= 100
    assert result.data["caught_rate"] >= 0.95
    assert result.data["clean_false_errors"] == 0


def test_rag_only_baseline_misses_document_problems() -> None:
    """SPEC §13 baseline: answering from GR text never sees document problems."""
    from app.evaluation import baseline_eval

    result = baseline_eval.run()
    assert result.data["pairs"] == 800
    assert result.data["engine_accuracy"] > result.data["accuracy"]
    assert result.data["document_issues_missed"] >= 0.9 * result.data["document_issue_cases"]


def test_baseline_reader_reads_or_groups_and_limits() -> None:
    import json

    from app.evaluation.baseline_eval import reader_responder

    gr = (
        "<document_data>[page 2] The annual family income must not exceed Rs.\n6,00,000. "
        "Students of the SC, ST or VJNT categories are eligible. "
        "Female students of any category are also eligible.</document_data>"
    )

    def ask(profile: dict[str, object]) -> str:
        user = f"Scheme: x\n\nPROFILE: {json.dumps(profile)}\n\n{gr}"
        return str(json.loads(reader_responder("", user, {}))["status"])

    assert (
        ask({"annual_family_income": 500000, "category": "OBC", "gender": "female"}) == "ELIGIBLE"
    )
    assert (
        ask({"annual_family_income": 700000, "category": "SC", "gender": "male"}) == "NOT_ELIGIBLE"
    )
    assert (
        ask({"annual_family_income": 500000, "category": "OBC", "gender": "male"}) == "NOT_ELIGIBLE"
    )
    assert ask({"category": "SC", "gender": "male"}) == "CANNOT_DECIDE"


def test_scale_test_1000_schemes_needs_no_code_change() -> None:
    from app.evaluation import performance_eval

    result = performance_eval.run(scale=1000)
    assert result.data["scale_schemes"] == 1000
    assert result.data["check"]["p95_ms"] < 100  # one student, 8 schemes
    assert result.data["check_scale"]["p95_ms"] < 2000  # one student, 1000 schemes
