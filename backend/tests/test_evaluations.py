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


# ---------------------------------------------------------------- journey v2, J6


def test_understanding_saves_nothing_and_catches_impossible_input() -> None:
    """Section 9 rows 1-2 (backend/eval/journey). Floors are the J6 results: a parser
    change that makes them worse fails here."""
    from app.evaluation import understanding_eval

    data = understanding_eval.run().data
    assert data["statements"] == 66
    assert data["saved_by_understanding"] == 0  # nothing saved before the student confirms
    assert data["saved_total"] == 0
    assert data["impossible_total"] == 30
    assert data["impossible_caught"] >= 28
    typed = [v for k, v in data["by_mode_language"].items() if k.startswith("typed/")]
    right = sum(t.get("correct", 0) for t in typed)
    said = right + sum(t.get("missed", 0) for t in typed)
    assert said == 312
    assert right >= 301


def test_spoken_text_keeps_decimal_numbers() -> None:
    from app.evaluation.understanding_eval import spoken

    assert spoken("Income 1.5 lakh. B.Com, SY!") == "income 1.5 lakh b com sy"
    assert spoken("मी मुलगी आहे, बी.एससी।") == "मी मुलगी आहे बी एससी"


def test_one_persona_walks_through_the_conversation() -> None:
    """The full 143-persona run is `scripts/evaluate.py conversation` (3 minutes) and,
    as assertions, tests/test_conversation.py. Here: the walk itself on one persona."""
    import yaml

    from app.evaluation.conversation_eval import CASES_FILE, converse, persona_values
    from app.evaluation.journey_db import new_student, scratch_db

    cases = yaml.safe_load(CASES_FILE.read_text("utf-8"))
    db = scratch_db()
    user = new_student(db, "walk")
    values = persona_values(cases, cases["personas"][0])
    asked, problems = converse(db, user.id, values)
    db.close()
    assert problems == []
    assert asked and len(asked) == len(set(asked))


def test_audit_is_reproducible_and_autofill_recordings_are_safe() -> None:
    from app.evaluation.journey_checks_eval import _audit, _autofill

    audit = _audit()
    assert audit["schemes"] == 69 and audit["reproducible"]
    assert audit["level_rules"] > 0 and audit["level_rules_without_quote"] == 0
    autofill = _autofill()
    assert autofill["real_pages"] == 0 and autofill["mock_pages"] == 14  # + Pragati Diploma
    assert autofill["sensitive_recorded"] == 0 and autofill["outside_its_map"] == 0
