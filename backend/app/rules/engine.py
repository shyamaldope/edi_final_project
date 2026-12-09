"""Deterministic eligibility engine + decision trace (SPEC F6).

Three-valued logic. Every node of the criteria tree evaluates to:
    pass     the condition holds
    fail     the condition does not hold
    unknown  we cannot tell (value missing, or the rule's value is not yet verified)

Combining children:
    all: any fail -> fail;  else any unknown -> unknown;  else pass
    any: any pass -> pass;  else any unknown -> unknown;  else fail
    not: pass <-> fail, unknown stays unknown

Scheme status:
    criteria fail                         -> NOT_ELIGIBLE
    criteria unknown                      -> CANNOT_DECIDE (tells the user what is missing)
    criteria pass + a document problem    -> ELIGIBLE_BUT_DOCUMENT_ISSUES
    criteria pass + documents fine        -> ELIGIBLE

The engine is pure: same scheme + profile + date always gives the same result.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel

from app.rules.dsl import (
    TODO,
    AllGroup,
    AnyGroup,
    Condition,
    LocalizedText,
    NotGroup,
    RequiredDocument,
    SchemeDSL,
    SourceRef,
    UnmappedCondition,
)
from app.rules.profile import (
    DocumentIssue,
    DocumentState,
    Profile,
    ProfileValue,
    ValueSource,
    age_on,
    financial_year_of,
    previous_financial_year,
)

Outcome = Literal["pass", "fail", "unknown"]
EligibilityStatus = Literal[
    "ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES", "NOT_ELIGIBLE", "CANNOT_DECIDE"
]


class TraceNode(BaseModel):
    """One node of the decision trace, shown as an expandable tree in the UI."""

    id: str | None = None
    kind: Literal["condition", "all", "any", "not"]
    result: Outcome
    field: str | None = None
    op: str | None = None
    expected: Any = None
    found: Any = None
    value_source: ValueSource | None = None  # which document the value came from
    rule_source: SourceRef | None = None  # which GR quote/page the rule came from
    reason: str | None = None  # why "unknown": missing_value / unverified_rule_value / ...
    children: list["TraceNode"] = []


class DocumentCheck(BaseModel):
    type: str
    mandatory: bool
    status: Literal["ok", "warning", "missing", "invalid", "not_provided"]
    document_id: str | None = None
    issues: list[DocumentIssue] = []
    # Passed through unchanged from the scheme's official required_documents entry (the
    # wording comes from the GR / scheme page; nothing is added here).
    note: str | None = None
    financial_year: str | None = None  # validity rule, e.g. "current_or_previous"


class SchemeResult(BaseModel):
    scheme_id: str
    scheme_version: int
    scheme_name: LocalizedText
    synthetic: bool
    status: EligibilityStatus
    trace: TraceNode
    document_checks: list[DocumentCheck]
    unmapped_conditions: list[UnmappedCondition]
    missing_fields: list[str]
    failed_rules: list[str]
    unverified_rules: list[str]
    benefit_amount: float | None  # only when the scheme data marks it verified
    official_link: str | None
    department: str | None = None
    portal: str | None = None
    application_window: dict[str, str | None] = {}
    guideline_urls: list[dict[str, str | None]] = []
    official_link_is_general: bool = False


# --------------------------------------------------------------------------- values


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def lookup(profile: Profile, field: str, as_of: date) -> ProfileValue | None:
    """Get a profile value; `age` is derived from date_of_birth when not given."""
    found = profile.get(field)
    if found is not None:
        return found
    if field == "age":
        dob = profile.get("date_of_birth")
        dob_date = _as_date(dob.value) if dob else None
        if dob and dob_date and dob_date <= as_of:
            source = dob.source.model_copy(update={"method": "derived"})
            return ProfileValue(value=age_on(dob_date, as_of), source=source)
    return None


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _compare(op: str, found: Any, expected: Any) -> Outcome:
    """Apply one operator. Returns 'unknown' on a type mismatch instead of guessing."""
    if op in ("<", "<=", ">", ">="):
        if not (_is_number(found) and _is_number(expected)):
            return "unknown"
        ok = {
            "<": found < expected,
            "<=": found <= expected,
            ">": found > expected,
            ">=": found >= expected,
        }[op]
    elif op == "between":
        low, high = expected
        if not (_is_number(found) and _is_number(low) and _is_number(high)):
            return "unknown"
        ok = low <= found <= high
    elif op == "==":
        ok = found == expected
    elif op == "!=":
        ok = found != expected
    elif op == "in":
        ok = found in expected
    elif op == "not_in":
        ok = found not in expected
    else:
        return "unknown"
    return "pass" if ok else "fail"


def _contains_todo(value: Any) -> bool:
    if value == TODO:
        return True
    return isinstance(value, list) and TODO in value


# --------------------------------------------------------------------------- criteria


def evaluate_condition(cond: Condition, profile: Profile, as_of: date) -> TraceNode:
    node = TraceNode(
        id=cond.id,
        kind="condition",
        result="unknown",
        field=cond.field,
        op=cond.op,
        expected=cond.value,
        rule_source=cond.source,
    )
    if _contains_todo(cond.value):
        node.reason = "unverified_rule_value"
        return node

    found = lookup(profile, cond.field, as_of)
    if cond.op == "exists":
        present = found is not None and found.value is not None
        node.found = present
        node.result = "pass" if present == cond.value else "fail"
        return node

    if found is None or found.value is None:
        node.reason = "missing_value"
        return node

    node.found = found.value
    node.value_source = found.source
    node.result = _compare(cond.op, found.value, cond.value)
    if node.result == "unknown":
        node.reason = "type_mismatch"
    return node


def _combine_all(results: list[Outcome]) -> Outcome:
    if "fail" in results:
        return "fail"
    return "unknown" if "unknown" in results else "pass"


def _combine_any(results: list[Outcome]) -> Outcome:
    if "pass" in results:
        return "pass"
    return "unknown" if "unknown" in results else "fail"


def evaluate_node(node: Any, profile: Profile, as_of: date) -> TraceNode:
    if isinstance(node, Condition):
        return evaluate_condition(node, profile, as_of)
    if isinstance(node, AllGroup):
        kids = [evaluate_node(c, profile, as_of) for c in node.all]
        return TraceNode(
            id=node.id, kind="all", result=_combine_all([k.result for k in kids]), children=kids
        )
    if isinstance(node, AnyGroup):
        kids = [evaluate_node(c, profile, as_of) for c in node.any]
        return TraceNode(
            id=node.id, kind="any", result=_combine_any([k.result for k in kids]), children=kids
        )
    if isinstance(node, NotGroup):
        kid = evaluate_node(node.not_, profile, as_of)
        flipped: Outcome = {"pass": "fail", "fail": "pass", "unknown": "unknown"}[kid.result]  # type: ignore[assignment]
        return TraceNode(id=node.id, kind="not", result=flipped, children=[kid])
    raise TypeError(f"Unknown criteria node: {type(node).__name__}")


def _walk(trace: TraceNode) -> list[TraceNode]:
    return [trace] + [n for child in trace.children for n in _walk(child)]


def _blocking(trace: TraceNode) -> list[TraceNode]:
    """The conditions that really make this node fail (used to explain "why not").

    A leaf's own result is not enough: inside a `not`, the inner condition "fails"
    exactly when the rule is satisfied, and in an `any` group that passes, the other
    branches failing does not matter.
    """
    if trace.result != "fail":
        return []
    if trace.kind == "condition":
        return [trace]
    if trace.kind == "not":  # failed because the inner rule holds, e.g. "management quota"
        return [n for n in _walk(trace.children[0]) if n.kind == "condition" and n.result == "pass"]
    return [n for child in trace.children for n in _blocking(child)]


# --------------------------------------------------------------------------- documents


def _validity_issues(req: RequiredDocument, doc: DocumentState, as_of: date) -> list[DocumentIssue]:
    """Date-based checks from the scheme's document rules."""
    issues: list[DocumentIssue] = []
    validity = req.validity
    if validity and validity.financial_year in ("current", "current_or_previous"):
        current = financial_year_of(as_of)
        allowed = [current]
        if validity.financial_year == "current_or_previous":
            allowed.append(previous_financial_year(current))
        if doc.financial_year is None:
            issues.append(DocumentIssue(code="financial_year_unknown", severity="warn"))
        elif doc.financial_year not in allowed:
            issues.append(
                DocumentIssue(
                    code="wrong_financial_year",
                    severity="fail",
                    field="financial_year",
                    detail={"found": doc.financial_year, "allowed": allowed},
                )
            )
    if (
        (validity is None or validity.must_not_be_expired)
        and doc.expiry_date
        and (doc.expiry_date < as_of)
    ):
        issues.append(
            DocumentIssue(
                code="expired",
                severity="fail",
                field="expiry_date",
                detail={"expiry_date": doc.expiry_date.isoformat()},
            )
        )
    if doc.issue_date and doc.issue_date > as_of:
        issues.append(
            DocumentIssue(
                code="future_issue_date",
                severity="fail",
                field="issue_date",
                detail={"issue_date": doc.issue_date.isoformat()},
            )
        )
    return issues


def check_documents(scheme: SchemeDSL, profile: Profile, as_of: date) -> list[DocumentCheck]:
    checks: list[DocumentCheck] = []
    for req in scheme.required_documents:
        candidates = profile.documents_of_type(req.type)
        if not candidates:
            checks.append(
                DocumentCheck(
                    type=req.type,
                    mandatory=req.mandatory,
                    status="missing" if req.mandatory else "not_provided",
                    note=req.note,
                    financial_year=req.validity.financial_year if req.validity else None,
                )
            )
            continue
        # If the student uploaded several, judge the best one (fewest blocking issues).
        evaluated = []
        for doc in candidates:
            issues = list(doc.issues) + _validity_issues(req, doc, as_of)
            blocking = sum(1 for i in issues if i.severity == "fail")
            evaluated.append((blocking, len(issues), doc, issues))
        evaluated.sort(key=lambda t: (t[0], t[1]))
        blocking, _, doc, issues = evaluated[0]
        status: Literal["ok", "warning", "invalid"] = (
            "invalid" if blocking else ("warning" if issues else "ok")
        )
        checks.append(
            DocumentCheck(
                type=req.type,
                mandatory=req.mandatory,
                status=status,
                document_id=doc.document_id,
                issues=issues,
                note=req.note,
                financial_year=req.validity.financial_year if req.validity else None,
            )
        )
    return checks


def _blocks(check: DocumentCheck) -> bool:
    return check.mandatory and check.status in ("missing", "invalid")


# --------------------------------------------------------------------------- scheme


def _is_general_portal(url: str | None) -> bool:
    if not url:
        return False
    stripped = url.rstrip("/").lower()
    return stripped in {
        "https://scholarships.gov.in",
        "http://scholarships.gov.in",
        "https://mahadbt.maharashtra.gov.in",
        "http://mahadbt.maharashtra.gov.in",
    }


def evaluate_scheme(scheme: SchemeDSL, profile: Profile, as_of: date | None = None) -> SchemeResult:
    today = as_of or date.today()
    trace = evaluate_node(scheme.criteria, profile, today)
    doc_checks = check_documents(scheme, profile, today)
    leaves = [n for n in _walk(trace) if n.kind == "condition"]

    status: EligibilityStatus
    if trace.result == "fail":
        status = "NOT_ELIGIBLE"
    elif trace.result == "unknown":
        status = "CANNOT_DECIDE"
    elif any(_blocks(c) for c in doc_checks):
        status = "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    else:
        status = "ELIGIBLE"

    amount = scheme.benefit.amount
    verified_amount = (
        float(amount)
        if scheme.benefit.amount_verified and isinstance(amount, int | float)
        else None
    )
    return SchemeResult(
        scheme_id=scheme.scheme_id,
        scheme_version=scheme.version,
        scheme_name=scheme.name,
        synthetic=scheme.synthetic,
        status=status,
        trace=trace,
        document_checks=doc_checks,
        unmapped_conditions=scheme.unmapped_conditions,
        missing_fields=sorted({n.field for n in leaves if n.reason == "missing_value" and n.field}),
        failed_rules=[n.id for n in _blocking(trace) if n.id],
        unverified_rules=[n.id for n in leaves if n.reason == "unverified_rule_value" and n.id],
        benefit_amount=verified_amount,
        official_link=scheme.official_link,
        department=scheme.department,
        portal=scheme.catalogue.portal if scheme.catalogue else None,
        application_window={
            "start": str(scheme.application_window.start)
            if scheme.application_window.start
            else None,
            "end": str(scheme.application_window.end) if scheme.application_window.end else None,
        },
        guideline_urls=[
            {"doc_id": s.doc_id, "title": s.title, "url": s.url} for s in scheme.sources if s.url
        ],
        official_link_is_general=_is_general_portal(scheme.official_link),
    )


def evaluate_all(
    schemes: list[SchemeDSL], profile: Profile, as_of: date | None = None
) -> list[SchemeResult]:
    return [evaluate_scheme(s, profile, as_of) for s in schemes]
