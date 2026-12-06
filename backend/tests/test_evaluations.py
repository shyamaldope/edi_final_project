"""Evaluations used as regression tests: if a number drops, a test fails."""

from app.evaluation import engine_eval


def test_engine_matches_oracle_on_profiles_jsonl() -> None:
    result = engine_eval.run()
    assert result.data["pairs"] == 800
    assert result.data["accuracy"] == 1.0, result.data["mismatches"][:5]
    assert result.data["false_positives"] == 0
