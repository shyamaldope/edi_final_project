"""Field extraction from OCR lines (SPEC F2), with the box of every value.

Steps
1. `to_rows`: OCR often returns "Name:" and "Priya Patil" as two boxes on one row;
   boxes whose vertical centres line up are merged into one row (box = union).
2. Find where each field is printed, two interchangeable ways:
   * `regex_find`: label patterns ("Annual Family Income: ...") = the baseline.
   * `llm_find`: the LLM gets the numbered rows and returns, per field, the row
     number and the value text copied from that row (prompt doc_extract.v1). It
     never returns a box or a final value: the box comes from the row it names,
     and a value that is NOT written in that row is dropped (no invented values).
3. `normalize.normalise` turns the printed text into the profile value.

In mock mode the "LLM" is `regex_responder`, i.e. the regex finder behind the LLM
interface, so the whole LLM path (masking, wrapping, validation, logging) runs
offline. The evaluation reports this honestly: mock LLM = regex baseline.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.documents.classify import KEYWORDS, classify
from app.documents.normalize import Normalised, normalise, parse_course
from app.documents.ocr import Box, OcrLine, OcrPage
from app.llm.client import LLMClient
from app.llm.providers import MockProvider

PROMPT_NAME = "doc_extract"
PROMPT_VERSION = 1
DOC_TYPES = list(KEYWORDS)

# Fields each document type can provide. "course" is split into level + stream.
DOC_FIELDS: dict[str, list[str]] = {
    "aadhaar": ["name", "date_of_birth", "gender", "aadhaar_last4"],
    "income_certificate": [
        "name",
        "father_name",
        "district",
        "annual_family_income",
        "financial_year",
        "issue_date",
    ],
    "caste_certificate": ["name", "father_name", "caste", "category", "district", "issue_date"],
    "caste_validity_certificate": ["name", "caste", "category", "issue_date"],
    "domicile_certificate": ["name", "date_of_birth", "domicile_state", "district", "issue_date"],
    "marksheet": ["name", "previous_marks_percentage"],
    "bonafide_certificate": ["name", "institution_type", "course", "course_year", "issue_date"],
    "admission_letter": ["name", "course", "course_year", "admission_type", "issue_date"],
    "disability_certificate": ["name", "disability_percentage", "issue_date", "expiry_date"],
    "hostel_certificate": ["name", "is_hosteller", "issue_date"],
    "gap_certificate": ["name", "issue_date"],
    "school_leaving_certificate": ["name", "date_of_birth", "issue_date"],
    "birth_certificate": ["name", "date_of_birth", "gender", "issue_date"],
}
ALL_FIELDS = sorted({f for fields in DOC_FIELDS.values() for f in fields})

# Printed labels, most specific first ("Father's Name" before "Name").
LABELS: list[tuple[str, str]] = [
    ("father_name", r"father'?s?\s*name|father|वडिलांचे नाव"),
    ("annual_family_income", r"annual\s*(family)?\s*income|income|वार्षिक उत्पन्न"),
    ("financial_year", r"financial\s*year|f\.?\s?y\.?|आर्थिक वर्ष"),
    ("date_of_birth", r"date\s*of\s*birth|d\.?\s?o\.?\s?b\.?|जन्म\s*तारीख"),
    ("issue_date", r"date\s*of\s*[il1|]ssue|[il1|]ssue\s*date|[il1|]ssued\s*on|दिनांक"),
    ("expiry_date", r"valid\s*(until|upto|up\s*to|till)|expiry\s*date|वैधता"),
    ("aadhaar_last4", r"aadhaar\s*(no\.?|number)|आधार\s*क्रमांक"),
    ("disability_percentage", r"disability\s*percentage|percentage\s*of\s*disability"),
    ("previous_marks_percentage", r"percentage|टक्केवारी"),
    ("institution_type", r"institution\s*type|type\s*of\s*institution"),
    ("admission_type", r"admission\s*type|type\s*of\s*admission"),
    ("is_hosteller", r"hostel\s*resident|staying\s*in\s*hostel"),
    ("domicile_state", r"domicile|अधिवास"),
    ("course", r"course|programme|अभ्यासक्रम"),
    ("course_year", r"year|वर्ष"),
    ("category", r"category|प्रवर्ग"),
    ("caste", r"caste|जात"),
    ("district", r"district|जिल्हा"),
    ("gender", r"gender|sex|लिंग"),
    ("name", r"name|नाव"),
]
# A label must be followed by ":" or "-" (OCR may add a "." or drop spaces), so a
# title row like "CASTE CERTIFICATE" is not read as "Caste: CERTIFICATE".
_SEPARATOR = r"\s*\.?\s*[:;\-–]\s*"
_LABEL_RES = [(f, re.compile(rf"^\s*(?:{p}){_SEPARATOR}(?P<value>.+)$", re.I)) for f, p in LABELS]


# ------------------------------------------------------------------ rows


@dataclass
class Row:
    index: int
    page: int
    text: str
    confidence: float
    box: Box


def _merge_row(index: int, page: int, lines: list[OcrLine]) -> Row:
    """One row from OCR boxes that sit on the same line: text left to right, union box."""
    lines = sorted(lines, key=lambda ln: ln.box[0])
    box = (
        min(ln.box[0] for ln in lines),
        min(ln.box[1] for ln in lines),
        max(ln.box[2] for ln in lines),
        max(ln.box[3] for ln in lines),
    )
    text = " ".join(ln.text for ln in lines)
    return Row(index, page, text, min(ln.confidence for ln in lines), box)


def to_rows(pages: list[OcrPage]) -> list[Row]:
    """Group boxes whose vertical centre is within half a line height of the row's
    first box."""
    rows: list[Row] = []
    for page in pages:
        current: list[OcrLine] = []
        for line in sorted(page.lines, key=lambda ln: (ln.box[1] + ln.box[3]) / 2):
            if current:
                ref = current[0].box
                centre = (line.box[1] + line.box[3]) / 2
                if abs(centre - (ref[1] + ref[3]) / 2) > (ref[3] - ref[1]) / 2:
                    rows.append(_merge_row(len(rows), page.page, current))
                    current = []
            current.append(line)
        if current:
            rows.append(_merge_row(len(rows), page.page, current))
    return rows


def format_rows(rows: list[Row]) -> str:
    return "\n".join(f"[{r.index}] {r.text}" for r in rows)


# ------------------------------------------------------------------ finding fields


class FoundField(BaseModel):
    """Where a field is printed. Same shape for the regex finder and the LLM."""

    model_config = ConfigDict(extra="forbid")
    name: str
    text: str = Field(description="The value exactly as printed in that row")
    row: int = Field(description="The [n] number of the row the value is printed in")
    confidence: float = Field(ge=0, le=1)


class DocExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_type: str = Field(description="One of the listed types, or unknown")
    fields: list[FoundField]


def regex_find(rows: list[tuple[int, str]], doc_type: str | None) -> list[FoundField]:
    """Label patterns on each row. Only fields this document type can provide."""
    allowed = set(DOC_FIELDS.get(doc_type or "", ALL_FIELDS))
    found: dict[str, FoundField] = {}
    for index, text in rows:
        for name, pattern in _LABEL_RES:
            match = pattern.match(text)
            if not match:
                continue
            if name in allowed and name not in found:  # first occurrence wins
                found[name] = FoundField(
                    name=name, text=match.group("value").strip(), row=index, confidence=0.9
                )
            break  # a row has one label: the most specific one that matched
    return list(found.values())


def regex_responder(system: str, user: str, schema: dict[str, Any]) -> str:
    """Mock LLM: reads the numbered rows from the prompt and runs the regex finder.
    It ignores any instruction inside the document, like a well-behaved model."""
    rows = [(int(m.group(1)), m.group(2)) for m in re.finditer(r"^\[(\d+)\] (.*)$", user, re.M)]
    hint = re.search(r"^Document type: (\S+)", user, re.M)
    doc_type = hint.group(1) if hint and hint.group(1) in DOC_FIELDS else None
    if doc_type is None:
        doc_type = classify("\n".join(t for _, t in rows)).doc_type
    fields = regex_find(rows, doc_type)
    return json.dumps(
        {"doc_type": doc_type or "unknown", "fields": [f.model_dump() for f in fields]}
    )


def default_client(call_logger: Any = None) -> LLMClient:
    from app.core.config import get_settings  # noqa: PLC0415 (avoid import cycle at load)

    if get_settings().llm_provider == "mock":
        provider = MockProvider(model="mock-regex-extractor", responder=regex_responder)
        return LLMClient(provider=provider, call_logger=call_logger)
    return LLMClient(call_logger=call_logger)


def llm_find(rows: list[Row], doc_type: str | None, client: LLMClient) -> DocExtraction:
    return client.generate(
        PROMPT_NAME,
        DocExtraction,
        variables={
            "doc_types": ", ".join(DOC_TYPES),
            "fields": "\n".join(f"   - {t}: {', '.join(f)}" for t, f in DOC_FIELDS.items()),
            "doc_type": doc_type or "unknown",
            "document": format_rows(rows),
        },
        untrusted={"document"},
        prompt_version=PROMPT_VERSION,
    )


# ------------------------------------------------------------------ result


@dataclass
class FieldValue:
    name: str
    value: Normalised
    raw_text: str
    confidence: float
    page: int
    bbox: Box
    method: str


@dataclass
class ExtractionResult:
    doc_type: str | None
    type_confidence: float
    type_method: str | None
    method: str
    fields: list[FieldValue] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # LLM values not found in their row


def _squash(text: str) -> str:
    return re.sub(r"[\s,]+", "", text).lower()


def build_fields(
    found: list[FoundField], rows: list[Row], doc_type: str | None, method: str
) -> tuple[list[FieldValue], list[str]]:
    """Ground each found value in its row, attach the row's box, normalise."""
    allowed = set(DOC_FIELDS.get(doc_type or "", ALL_FIELDS))
    values: list[FieldValue] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item.name not in allowed or item.name in seen:
            continue
        if not 0 <= item.row < len(rows) or _squash(item.text) not in _squash(rows[item.row].text):
            dropped.append(item.name)  # hallucinated or mis-pointed: never shown
            continue
        seen.add(item.name)
        row = rows[item.row]
        confidence = round(min(item.confidence, row.confidence), 3)
        if item.name == "course":
            level, stream = parse_course(item.text)
            for name, value in (("course_level", level), ("course_stream", stream)):
                values.append(
                    FieldValue(
                        name,
                        value,
                        item.text,
                        confidence if value else 0.3,
                        row.page,
                        row.box,
                        method,
                    )
                )
            continue
        normalised = normalise(item.name, item.text)
        values.append(
            FieldValue(
                item.name,
                normalised,
                item.text,
                confidence if normalised is not None else 0.3,
                row.page,
                row.box,
                method,
            )
        )
    return values, dropped


def extract_document(
    pages: list[OcrPage],
    client: LLMClient | None = None,
    use_llm: bool = True,
    doc_type: str | None = None,
) -> ExtractionResult:
    """Classify (unless `doc_type` is given by the user) and extract fields."""
    rows = to_rows(pages)
    type_method: str | None = "user" if doc_type else None
    type_confidence = 1.0 if doc_type else 0.0
    if doc_type is None:
        guess = classify("\n".join(r.text for r in rows))
        if guess.doc_type:
            doc_type, type_confidence, type_method = guess.doc_type, guess.confidence, "keywords"
    if not use_llm:
        found = regex_find([(r.index, r.text) for r in rows], doc_type)
        fields, dropped = build_fields(found, rows, doc_type, "regex")
        return ExtractionResult(doc_type, type_confidence, type_method, "regex", fields, dropped)

    result = llm_find(rows, doc_type, client or default_client())
    if doc_type is None and result.doc_type in DOC_FIELDS:
        # Keywords found nothing: the LLM's guess is used, with lower confidence.
        doc_type, type_confidence, type_method = result.doc_type, 0.6, "llm"
    fields, dropped = build_fields(result.fields, rows, doc_type, "llm")
    return ExtractionResult(doc_type, type_confidence, type_method, "llm", fields, dropped)
