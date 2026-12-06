"""The verified profile the engine evaluates (SPEC F4, F6).

Every value remembers where it came from (document + field + trust level), so the
decision trace can link "found: 1,80,000" back to the box on the income certificate.
"""

from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel


class Trust(StrEnum):
    """SPEC F4: issuer data (DigiLocker) and QR-verified > OCR > typed."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


SourceMethod = Literal["digilocker", "qr", "pdf_text", "ocr", "typed", "derived", "simulated"]

TRUST_BY_METHOD: dict[str, Trust] = {
    "digilocker": Trust.HIGH,
    "qr": Trust.HIGH,
    "pdf_text": Trust.MEDIUM,
    "ocr": Trust.MEDIUM,
    "typed": Trust.LOW,
    "derived": Trust.MEDIUM,
    "simulated": Trust.LOW,
}


class ValueSource(BaseModel):
    method: SourceMethod
    trust: Trust
    document_id: str | None = None
    document_type: str | None = None
    field_id: str | None = None  # id of the extracted field (links to its bounding box)


class ProfileValue(BaseModel):
    value: Any
    source: ValueSource


class DocumentIssue(BaseModel):
    """A problem found on a document by quality/consistency/validity checks."""

    code: str  # e.g. "name_mismatch", "wrong_financial_year", "expired", "blurry"
    severity: Literal["warn", "fail"]
    field: str | None = None
    detail: dict[str, Any] = {}


class DocumentState(BaseModel):
    document_id: str
    type: str
    financial_year: str | None = None  # "2025-26"
    issue_date: date | None = None
    expiry_date: date | None = None
    issues: list[DocumentIssue] = []


class Profile(BaseModel):
    values: dict[str, ProfileValue] = {}
    documents: list[DocumentState] = []

    def get(self, field: str) -> ProfileValue | None:
        return self.values.get(field)

    def documents_of_type(self, doc_type: str) -> list[DocumentState]:
        return [d for d in self.documents if d.type == doc_type]

    @classmethod
    def from_plain(
        cls,
        values: dict[str, Any],
        documents: list[DocumentState] | None = None,
        method: SourceMethod = "typed",
    ) -> "Profile":
        """Build a profile from plain values (tests, what-if, typed answers)."""
        source = ValueSource(method=method, trust=TRUST_BY_METHOD[method])
        return cls(
            values={k: ProfileValue(value=v, source=source) for k, v in values.items()},
            documents=documents or [],
        )


def age_on(dob: date, on: date) -> int:
    """Completed years between date of birth and `on`."""
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def financial_year_of(day: date) -> str:
    """Indian financial year (April to March) containing `day`, as '2026-27'."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def previous_financial_year(fy: str) -> str:
    start = int(fy[:4]) - 1
    return f"{start}-{(start + 1) % 100:02d}"
