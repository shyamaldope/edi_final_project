"""Hand-written engine tests (Phase 1 AC: 100% pass). Expected answers worked out by hand."""

from datetime import date
from typing import Any

import pytest

from app.rules.dsl import TODO, SchemeDSL
from app.rules.engine import evaluate_condition, evaluate_scheme
from app.rules.profile import DocumentIssue, DocumentState, Profile, ProfileValue, ValueSource

AS_OF = date(2026, 12, 6)  # financial year 2026-27, previous 2025-26


def scheme(
    criteria: dict[str, Any], docs: list[dict[str, Any]] | None = None, **extra: Any
) -> SchemeDSL:
    return SchemeDSL.model_validate(
        {
            "scheme_id": "test_scheme",
            "name": {"en": "Test"},
            "benefit": {"description": {"en": "x"}, "amount": 1000, "amount_verified": True},
            "criteria": criteria,
            "required_documents": docs or [],
            "synthetic": True,
            **extra,
        }
    )


def c(rid: str, field: str, op: str, value: Any) -> dict[str, Any]:
    return {
        "id": rid,
        "field": field,
        "op": op,
        "value": value,
        "source": {"doc_id": "gr1", "page": 3, "quote": f"quote for {rid}"},
    }


def status(s: SchemeDSL, values: dict[str, Any], docs: list[DocumentState] | None = None) -> str:
    return evaluate_scheme(s, Profile.from_plain(values, docs), AS_OF).status


# ---------------------------------------------------------------- operators


@pytest.mark.parametrize(
    ("op", "value", "found", "expected"),
    [
        ("==", "female", "female", "pass"),
        ("==", "female", "male", "fail"),
        ("!=", "OPEN", "SC", "pass"),
        ("!=", "OPEN", "OPEN", "fail"),
        ("<", 100, 99, "pass"),
        ("<", 100, 100, "fail"),
        ("<=", 250000, 250000, "pass"),
        ("<=", 250000, 250001, "fail"),
        (">", 40, 41, "pass"),
        (">", 40, 40, "fail"),
        (">=", 60, 60, "pass"),
        (">=", 60, 59.99, "fail"),
        ("in", ["SC", "ST"], "ST", "pass"),
        ("in", ["SC", "ST"], "OBC", "fail"),
        ("not_in", ["management"], "cap", "pass"),
        ("not_in", ["management"], "management", "fail"),
        ("between", [75, 100], 75, "pass"),
        ("between", [75, 100], 100, "pass"),
        ("between", [75, 100], 74.5, "fail"),
        ("==", True, True, "pass"),
        ("==", True, False, "fail"),
    ],
)
def test_operators(op: str, value: Any, found: Any, expected: str) -> None:
    from app.rules.dsl import Condition

    cond = Condition.model_validate(c("r", "f", op, value))
    assert evaluate_condition(cond, Profile.from_plain({"f": found}), AS_OF).result == expected


def test_exists_operator() -> None:
    from app.rules.dsl import Condition

    cond = Condition.model_validate(c("r", "disability_percentage", "exists", True))
    assert (
        evaluate_condition(cond, Profile.from_plain({"disability_percentage": 40}), AS_OF).result
        == "pass"
    )
    assert evaluate_condition(cond, Profile.from_plain({}), AS_OF).result == "fail"


def test_type_mismatch_is_unknown_not_guess() -> None:
    from app.rules.dsl import Condition

    cond = Condition.model_validate(c("r", "annual_family_income", "<=", 250000))
    node = evaluate_condition(cond, Profile.from_plain({"annual_family_income": "two lakh"}), AS_OF)
    assert (node.result, node.reason) == ("unknown", "type_mismatch")


def test_bool_is_not_a_number() -> None:
    from app.rules.dsl import Condition

    cond = Condition.model_validate(c("r", "x", ">=", 1))
    assert evaluate_condition(cond, Profile.from_plain({"x": True}), AS_OF).result == "unknown"


# ---------------------------------------------------------------- three-valued logic

INCOME_SC = {
    "id": "root",
    "all": [c("r1", "category", "in", ["SC", "ST"]), c("r2", "annual_family_income", "<=", 250000)],
}


def test_all_pass_is_eligible() -> None:
    assert (
        status(scheme(INCOME_SC), {"category": "SC", "annual_family_income": 180000}) == "ELIGIBLE"
    )


def test_one_fail_is_not_eligible_even_if_other_missing() -> None:
    # fail beats unknown in an "all" group
    assert status(scheme(INCOME_SC), {"category": "OBC"}) == "NOT_ELIGIBLE"


def test_missing_value_cannot_decide() -> None:
    result = evaluate_scheme(scheme(INCOME_SC), Profile.from_plain({"category": "SC"}), AS_OF)
    assert result.status == "CANNOT_DECIDE"
    assert result.missing_fields == ["annual_family_income"]


def test_any_group() -> None:
    crit = {
        "id": "root",
        "any": [c("a", "category", "in", ["SC"]), c("b", "gender", "==", "female")],
    }
    s = scheme(crit)
    assert status(s, {"category": "OPEN", "gender": "female"}) == "ELIGIBLE"
    assert status(s, {"category": "OPEN", "gender": "male"}) == "NOT_ELIGIBLE"
    # pass beats unknown in an "any" group
    assert status(s, {"category": "SC"}) == "ELIGIBLE"
    assert status(s, {"category": "OPEN"}) == "CANNOT_DECIDE"


def test_not_group() -> None:
    s = scheme({"id": "root", "not": c("m", "admission_type", "==", "management")})
    assert status(s, {"admission_type": "cap"}) == "ELIGIBLE"
    assert status(s, {"admission_type": "management"}) == "NOT_ELIGIBLE"
    assert status(s, {}) == "CANNOT_DECIDE"


def test_nested_groups() -> None:
    crit = {
        "id": "root",
        "all": [
            c("r1", "annual_family_income", "<=", 600000),
            {
                "id": "g",
                "any": [c("r2", "category", "in", ["SC", "ST"]), c("r3", "gender", "==", "female")],
            },
        ],
    }
    s = scheme(crit)
    assert (
        status(s, {"annual_family_income": 500000, "category": "OPEN", "gender": "female"})
        == "ELIGIBLE"
    )
    assert status(s, {"annual_family_income": 700000, "category": "SC"}) == "NOT_ELIGIBLE"
    assert (
        status(s, {"annual_family_income": 500000, "category": "OPEN", "gender": "male"})
        == "NOT_ELIGIBLE"
    )


def test_todo_rule_value_is_unknown_never_pass() -> None:
    s = scheme({"id": "root", "all": [c("r1", "annual_family_income", "<=", TODO)]})
    result = evaluate_scheme(s, Profile.from_plain({"annual_family_income": 1}), AS_OF)
    assert result.status == "CANNOT_DECIDE"
    assert result.unverified_rules == ["r1"]
    assert result.trace.children[0].reason == "unverified_rule_value"


def test_age_derived_from_date_of_birth() -> None:
    s = scheme({"id": "root", "all": [c("r1", "age", "<=", 35)]})
    # born 1991-12-07 -> 34 on 2026-12-06 ; born 1991-12-06 -> 35 ; born 1990-12-06 -> 36
    assert status(s, {"date_of_birth": "1991-12-07"}) == "ELIGIBLE"
    assert status(s, {"date_of_birth": date(1991, 12, 6)}) == "ELIGIBLE"
    assert status(s, {"date_of_birth": "1990-12-06"}) == "NOT_ELIGIBLE"


# ---------------------------------------------------------------- trace


def test_trace_links_rule_source_and_value_source() -> None:
    source = ValueSource(
        method="ocr",
        trust="medium",
        document_id="doc-7",
        document_type="income_certificate",
        field_id="f-3",
    )
    profile = Profile(
        values={
            "category": ProfileValue(value="SC", source=source),
            "annual_family_income": ProfileValue(value=300000, source=source),
        }
    )
    result = evaluate_scheme(scheme(INCOME_SC), profile, AS_OF)
    income = result.trace.children[1]
    assert income.result == "fail"
    assert (income.expected, income.found) == (250000, 300000)
    assert income.rule_source is not None and income.rule_source.page == 3
    assert income.rule_source.quote == "quote for r2"
    assert income.value_source is not None and income.value_source.field_id == "f-3"
    assert result.failed_rules == ["r2"]


# ---------------------------------------------------------------- documents

DOCS = [
    {"type": "income_certificate", "validity": {"financial_year": "current_or_previous"}},
    {"type": "caste_validity_certificate"},
]
GOOD_VALUES = {"category": "SC", "annual_family_income": 100000}


def doc(dtype: str, fy: str | None = None, **kw: Any) -> DocumentState:
    return DocumentState(document_id=f"{dtype}-1", type=dtype, financial_year=fy, **kw)


def test_documents_ok() -> None:
    docs = [doc("income_certificate", "2025-26"), doc("caste_validity_certificate")]
    assert status(scheme(INCOME_SC, DOCS), GOOD_VALUES, docs) == "ELIGIBLE"


def test_missing_mandatory_document() -> None:
    result = evaluate_scheme(
        scheme(INCOME_SC, DOCS),
        Profile.from_plain(GOOD_VALUES, [doc("income_certificate", "2026-27")]),
        AS_OF,
    )
    assert result.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    assert {d.type: d.status for d in result.document_checks}[
        "caste_validity_certificate"
    ] == "missing"


def test_wrong_financial_year() -> None:
    docs = [doc("income_certificate", "2024-25"), doc("caste_validity_certificate")]
    result = evaluate_scheme(scheme(INCOME_SC, DOCS), Profile.from_plain(GOOD_VALUES, docs), AS_OF)
    assert result.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    check = result.document_checks[0]
    assert check.status == "invalid"
    assert check.issues[0].code == "wrong_financial_year"
    assert check.issues[0].detail["allowed"] == ["2026-27", "2025-26"]


def test_expired_and_future_dated_documents() -> None:
    docs = [
        doc("income_certificate", "2026-27", expiry_date=date(2026, 3, 31)),
        doc("caste_validity_certificate", issue_date=date(2027, 1, 1)),
    ]
    result = evaluate_scheme(scheme(INCOME_SC, DOCS), Profile.from_plain(GOOD_VALUES, docs), AS_OF)
    codes = [i.code for chk in result.document_checks for i in chk.issues]
    assert codes == ["expired", "future_issue_date"]


def test_warning_issue_does_not_block() -> None:
    warn = DocumentIssue(code="name_minor_mismatch", severity="warn")
    docs = [doc("income_certificate", "2026-27", issues=[warn]), doc("caste_validity_certificate")]
    result = evaluate_scheme(scheme(INCOME_SC, DOCS), Profile.from_plain(GOOD_VALUES, docs), AS_OF)
    assert result.status == "ELIGIBLE"
    assert result.document_checks[0].status == "warning"


def test_best_of_several_uploads_is_used() -> None:
    docs = [
        doc("income_certificate", "2023-24"),
        doc("income_certificate", "2026-27"),
        doc("caste_validity_certificate"),
    ]
    assert status(scheme(INCOME_SC, DOCS), GOOD_VALUES, docs) == "ELIGIBLE"


def test_document_issues_do_not_matter_when_not_eligible() -> None:
    assert (
        status(scheme(INCOME_SC, DOCS), {"category": "OPEN", "annual_family_income": 1})
        == "NOT_ELIGIBLE"
    )


def test_optional_document_missing_is_fine() -> None:
    s = scheme(INCOME_SC, [{"type": "hostel_certificate", "mandatory": False}])
    result = evaluate_scheme(s, Profile.from_plain(GOOD_VALUES), AS_OF)
    assert result.status == "ELIGIBLE"
    assert result.document_checks[0].status == "not_provided"


# ---------------------------------------------------------------- benefit


def test_only_verified_amounts_are_reported() -> None:
    verified = scheme(INCOME_SC)
    unverified = scheme(
        INCOME_SC, benefit={"description": {"en": "x"}, "amount": 5000, "amount_verified": False}
    )
    p = Profile.from_plain(GOOD_VALUES)
    assert evaluate_scheme(verified, p, AS_OF).benefit_amount == 1000
    assert evaluate_scheme(unverified, p, AS_OF).benefit_amount is None


def test_engine_is_deterministic() -> None:
    s, p = (
        scheme(INCOME_SC, DOCS),
        Profile.from_plain(GOOD_VALUES, [doc("income_certificate", "2025-26")]),
    )
    assert evaluate_scheme(s, p, AS_OF) == evaluate_scheme(s, p, AS_OF)


def test_failed_rules_lists_only_conditions_that_block() -> None:
    """A satisfied `not` rule and a failed branch of a passing `any` are not reasons."""
    s = scheme(
        {
            "id": "root",
            "all": [
                {"id": "g", "any": [c("c_cat", "category", "in", ["SC", "ST"]),
                                    c("c_fem", "gender", "==", "female")]},
                {"id": "n", "not": c("c_mgmt", "admission_type", "==", "management")},
            ],
        }
    )  # fmt: skip
    as_of = date(2026, 12, 6)
    ok = Profile.from_plain({"category": "OBC", "gender": "female", "admission_type": "cap"}, [])
    assert evaluate_scheme(s, ok, as_of).failed_rules == []
    bad = Profile.from_plain(
        {"category": "OBC", "gender": "male", "admission_type": "management"}, []
    )
    assert evaluate_scheme(s, bad, as_of).failed_rules == ["c_cat", "c_fem", "c_mgmt"]
