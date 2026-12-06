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
