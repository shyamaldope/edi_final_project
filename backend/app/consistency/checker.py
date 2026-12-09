"""Cross-document consistency checker (SPEC F4) and the verified profile.

Input: the student's documents with their extracted fields. Output:
* issues: name/DOB/... differences between documents, validity problems (wrong
  financial year, expired, issue date in the future, caste validity missing),
  unreadable values and image-quality warnings. Each issue points at the exact
  document fields (with their boxes) so the UI can show them side by side (F3).
* profile: one value per field for the rule engine, taken from the most trusted
  document: DigiLocker / QR-verified (high) > PDF text / OCR (medium) > typed (low).

Deterministic code only. No LLM is involved in any decision here.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from rapidfuzz import fuzz

from app.consistency.names import compare_names, to_latin
from app.documents.extract import DOCUMENT_ONLY_FIELDS
from app.rules.profile import (
    TRUST_BY_METHOD,
    DocumentIssue,
    DocumentState,
    Profile,
    ProfileValue,
    SourceMethod,
    Trust,
    ValueSource,
    financial_year_of,
    previous_financial_year,
)

Severity = Literal["warn", "fail"]
TRUST_RANK = {Trust.HIGH: 3, Trust.MEDIUM: 2, Trust.LOW: 1}
# When trust is equal, the document that is normally the reference for identity.
TYPE_PRIORITY = [
    "aadhaar",
    "birth_certificate",
    "school_leaving_certificate",
    "domicile_certificate",
    "caste_certificate",
    "caste_validity_certificate",
    "income_certificate",
    "marksheet",
    "bonafide_certificate",
    "admission_letter",
    "disability_certificate",
    "hostel_certificate",
]
NAME_FIELDS = ["name", "father_name"]
EXACT_FIELDS = {
    "date_of_birth": "fail",
    "gender": "fail",
    "category": "fail",
    # Can legitimately differ (another financial year; a course changed), so only a warning:
    "annual_family_income": "warn",
    "course_level": "warn",
    "course_stream": "warn",
    "course_year": "warn",
}
RESERVED_CATEGORIES = {"SC", "ST", "OBC", "VJNT", "SBC", "SEBC"}


@dataclass
class FieldView:
    name: str
    value: Any
    field_id: int | None = None
    page: int = 1
    bbox: list[float] | None = None
    method: SourceMethod = "ocr"  # how this value was obtained (sets its trust)

    @property
    def trust(self) -> Trust:
        return TRUST_BY_METHOD[self.method]


@dataclass
class DocView:
    id: int
    doc_type: str | None
    fields: dict[str, FieldView] = field(default_factory=dict)
    quality_warnings: list[str] = field(default_factory=list)
    filename: str | None = None
    # The student checked the read values (CLAUDE.md rule 3). Unconfirmed documents are
    # still checked for problems, but their values never reach the eligibility profile.
    confirmed: bool = True


class IssueRef(BaseModel):
    """One document field involved in an issue (for the side-by-side view)."""

    document_id: int
    doc_type: str | None
    field: str | None = None
    field_id: int | None = None
    value: Any = None
    page: int = 1
    bbox: list[float] | None = None
    trust: Trust | None = None


class Issue(BaseModel):
    code: str  # i18n key: consistency.codes.<code>
    severity: Severity
    field: str | None = None
    reference: IssueRef | None = None  # the trusted value it was compared with
    documents: list[IssueRef] = []  # the document(s) with the problem
    detail: dict[str, Any] = {}


class ConsistencyReport(BaseModel):
    issues: list[Issue]
    profile: Profile

    @property
    def fails(self) -> int:
        return sum(i.severity == "fail" for i in self.issues)


def _ref(doc: DocView, f: FieldView | None = None) -> IssueRef:
    if f is None:
        return IssueRef(document_id=doc.id, doc_type=doc.doc_type)
    return IssueRef(
        document_id=doc.id,
        doc_type=doc.doc_type,
        field=f.name,
        field_id=f.field_id,
        value=f.value,
        page=f.page,
        bbox=f.bbox,
        trust=f.trust,
    )


def _rank(doc: DocView, f: FieldView) -> tuple[int, int]:
    """Higher = better reference: trust first, then the usual identity document."""
    priority = TYPE_PRIORITY.index(doc.doc_type) if doc.doc_type in TYPE_PRIORITY else 99
    return TRUST_RANK[f.trust], -priority


def _holders(docs: list[DocView], name: str) -> list[tuple[DocView, FieldView]]:
    """Documents that have a READ value for this field, most trusted first."""
    found = [
        (d, d.fields[name]) for d in docs if d.fields.get(name) and d.fields[name].value is not None
    ]
    return sorted(found, key=lambda pair: _rank(*pair), reverse=True)


# ------------------------------------------------------------------ comparisons


def compare_text_fields(docs: list[DocView]) -> list[Issue]:
    """Names, father's names and caste: compared with the name matcher."""
    issues: list[Issue] = []
    for name in [*NAME_FIELDS, "caste"]:
        holders = _holders(docs, name)
        if len(holders) < 2:
            continue
        ref_doc, ref_field = holders[0]
        for doc, f in holders[1:]:
            match = compare_names(str(ref_field.value), str(f.value))
            if match.verdict == "match":
                continue
            issues.append(
                Issue(
                    code=f"{name}_mismatch",
                    severity="warn" if match.verdict == "minor" else "fail",
                    field=name,
                    reference=_ref(ref_doc, ref_field),
                    documents=[_ref(doc, f)],
                    detail={
                        "verdict": match.verdict,
                        "reason": match.reason,
                        "score": match.score,
                        "diff_reference": match.diff_a,
                        "diff_document": match.diff_b,
                    },
                )
            )
    return issues


def compare_exact_fields(docs: list[DocView]) -> list[Issue]:
    issues: list[Issue] = []
    for name, severity in EXACT_FIELDS.items():
        holders = _holders(docs, name)
        for doc, f in holders[1:]:
            ref_doc, ref_field = holders[0]
            if f.value != ref_field.value:
                issues.append(
                    Issue(
                        code=f"{name}_mismatch",
                        severity=severity,
                        field=name,
                        reference=_ref(ref_doc, ref_field),
                        documents=[_ref(doc, f)],
                    )
                )
    # District: spelling may vary ("Ahmednagar" / "Ahmadnagar"); a real difference
    # can be legitimate (a student who moved), so it is a warning.
    holders = _holders(docs, "district")
    for doc, f in holders[1:]:
        ref_doc, ref_field = holders[0]
        # Marathi "पुणे" vs English "Pune": compare both in Latin letters.
        score = fuzz.ratio(to_latin(str(f.value)).lower(), to_latin(str(ref_field.value)).lower())
        if score < 85:
            issues.append(
                Issue(
                    code="district_mismatch",
                    severity="warn",
                    field="district",
                    reference=_ref(ref_doc, ref_field),
                    documents=[_ref(doc, f)],
                    detail={"score": score},
                )
            )
    return issues


# ------------------------------------------------------------------ validity


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def validity(docs: list[DocView], as_of: date) -> list[Issue]:
    issues: list[Issue] = []
    current = financial_year_of(as_of)
    allowed = [current, previous_financial_year(current)]
    for doc in docs:
        fy = doc.fields.get("financial_year")
        if doc.doc_type == "income_certificate" and fy and fy.value and fy.value not in allowed:
            issues.append(
                Issue(
                    code="wrong_financial_year",
                    severity="fail",
                    field="financial_year",
                    documents=[_ref(doc, fy)],
                    detail={"found": fy.value, "allowed": allowed},
                )
            )
        expiry = doc.fields.get("expiry_date")
        if expiry and (day := _date(expiry.value)) and day < as_of:
            issues.append(
                Issue(
                    code="expired",
                    severity="fail",
                    field="expiry_date",
                    documents=[_ref(doc, expiry)],
                    detail={"expired_on": str(day)},
                )
            )
        issued = doc.fields.get("issue_date")
        if issued and (day := _date(issued.value)) and day > as_of:
            issues.append(
                Issue(
                    code="future_issue_date",
                    severity="fail",
                    field="issue_date",
                    documents=[_ref(doc, issued)],
                    detail={"issue_date": str(day)},
                )
            )
    types = {d.doc_type for d in docs}
    for doc in docs:
        category = doc.fields.get("category")
        if (
            doc.doc_type == "caste_certificate"
            and category
            and category.value in RESERVED_CATEGORIES
            and "caste_validity_certificate" not in types
        ):
            # Many schemes for reserved categories also ask for the validity
            # certificate; the scheme rules decide whether it is required.
            issues.append(
                Issue(
                    code="caste_validity_missing",
                    severity="warn",
                    field="category",
                    documents=[_ref(doc, category)],
                )
            )
    return issues


def readability(docs: list[DocView]) -> list[Issue]:
    issues: list[Issue] = []
    for doc in docs:
        if doc.doc_type is None:
            issues.append(Issue(code="unknown_type", severity="warn", documents=[_ref(doc)]))
        for f in doc.fields.values():
            if f.value is None:
                issues.append(
                    Issue(
                        code="field_not_read",
                        severity="warn",
                        field=f.name,
                        documents=[_ref(doc, f)],
                    )
                )
        if doc.quality_warnings:
            issues.append(
                Issue(
                    code="image_quality",
                    severity="warn",
                    documents=[_ref(doc)],
                    detail={"quality": doc.quality_warnings},
                )
            )
    return issues


def missing_documents(docs: list[DocView], expected: list[str]) -> list[Issue]:
    have = {d.doc_type for d in docs}
    return [
        Issue(code="missing_document", severity="fail", detail={"doc_type": t})
        for t in expected
        if t not in have
    ]


# ------------------------------------------------------------------ profile


def unconfirmed(docs: list[DocView]) -> list[Issue]:
    """A read document the student has not confirmed yet: its values are not used."""
    return [
        Issue(code="not_confirmed", severity="warn", documents=[_ref(doc)])
        for doc in docs
        if doc.doc_type and not doc.confirmed
    ]


def build_profile(docs: list[DocView], issues: list[Issue]) -> Profile:
    values: dict[str, ProfileValue] = {}
    usable = [d for d in docs if d.confirmed]  # rule 3: only student-confirmed values
    names = {name for d in usable for name in d.fields} - DOCUMENT_ONLY_FIELDS
    for name in sorted(names):
        holders = _holders(usable, name)
        if not holders:
            continue
        doc, f = holders[0]
        values[name] = ProfileValue(
            value=f.value,
            source=ValueSource(
                method=f.method,
                trust=f.trust,
                document_id=str(doc.id),
                document_type=doc.doc_type,
                field_id=str(f.field_id) if f.field_id else None,
            ),
        )
    states = []
    for doc in docs:
        if doc.doc_type is None:
            continue
        mine = [i for i in issues if any(r.document_id == doc.id for r in i.documents)]
        fy = doc.fields.get("financial_year")
        states.append(
            DocumentState(
                document_id=str(doc.id),
                type=doc.doc_type,
                financial_year=fy.value if fy else None,
                issue_date=_date(doc.fields["issue_date"].value)
                if "issue_date" in doc.fields
                else None,
                expiry_date=_date(doc.fields["expiry_date"].value)
                if "expiry_date" in doc.fields
                else None,
                issues=[
                    DocumentIssue(code=i.code, severity=i.severity, field=i.field) for i in mine
                ],
            )
        )
    return Profile(values=values, documents=states)


def check_documents(
    docs: list[DocView], as_of: date, expected_types: list[str] | None = None
) -> ConsistencyReport:
    issues = (
        compare_text_fields(docs)
        + compare_exact_fields(docs)
        + validity(docs, as_of)
        + readability(docs)
        + missing_documents(docs, expected_types or [])
        + unconfirmed(docs)
    )
    issues.sort(key=lambda i: (i.severity != "fail", i.code))
    return ConsistencyReport(issues=issues, profile=build_profile(docs, issues))
