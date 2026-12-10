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

Gemini (`gemini_read`, prompt doc_read_gemini.v1), used only when DOC_AI_PROVIDER=gemini,
the key is set and the student gave the "ai_cloud" consent (see pipeline.py):
* it gets the OCR rows AND (vision) the page images, so it can read Marathi / Devanagari
  scans that the offline OCR cannot;
* a value it finds in an OCR row is grounded exactly like above (box from the row);
* a value it reads only from the image (not in its OCR row) is kept, marked "gemini_image",
  with no box and confidence capped at IMAGE_ONLY_CAP, so the student must check it;
* any Gemini failure (quota, timeout, bad answer...) falls back to the offline reader,
  and `info["fallback"]` says why. The upload never fails because of the AI.
Nothing read here is used for eligibility before the student confirms the document.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.pii import mask_aadhaar
from app.documents.classify import KEYWORDS, classify
from app.documents.normalize import Normalised, normalise, parse_course
from app.documents.ocr import Box, OcrLine, OcrPage
from app.llm.client import LLMClient, LLMOutputError, LLMUnavailableError
from app.llm.providers import Attachment, MockProvider

PROMPT_NAME = "doc_extract"
PROMPT_VERSION = 1
GEMINI_PROMPT = "doc_read_gemini"
GEMINI_PROMPT_VERSION = 2  # v2 (2026-12-07): field hints after the real-document test
IMAGE_ONLY_CAP = 0.7  # max confidence of a value the OCR could not see (read from the image)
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
    "marksheet": [
        "name",
        "date_of_birth",
        "qualification_level",
        "school_board",
        "university",
        "last_exam_passing_year",
        "course",
        "course_year",
        "current_semester",
        "previous_marks_percentage",
        "latest_sgpa",
        "latest_cgpa",
        "marks_obtained",
        "total_marks",
        "result_status",
        "institution_name",
    ],
    "bonafide_certificate": [
        "name",
        "institution_name",
        "institution_type",
        "course",
        "course_year",
        "issue_date",
    ],
    "admission_letter": [
        "name",
        "institution_name",
        "course",
        "course_year",
        "admission_type",
        "issue_date",
    ],
    "disability_certificate": ["name", "disability_percentage", "issue_date", "expiry_date"],
    "hostel_certificate": ["name", "is_hosteller", "issue_date"],
    "gap_certificate": ["name", "issue_date"],
    "school_leaving_certificate": ["name", "date_of_birth", "issue_date"],
    "birth_certificate": ["name", "date_of_birth", "gender", "issue_date"],
    # Documents that also carry values worth cross-checking.
    "ration_card": ["name", "district", "issue_date"],
    "fee_receipt": ["name", "institution_name", "course", "course_year", "issue_date"],
    "non_creamy_layer_certificate": [
        "name",
        "caste",
        "category",
        "financial_year",
        "issue_date",
        "expiry_date",
    ],
    "ews_certificate": [
        "name",
        "category",
        "annual_family_income",
        "financial_year",
        "issue_date",
        "expiry_date",
    ],
}
# Supporting documents: only checked for presence (and the name, for the consistency check).
SUPPORTING_TYPES = [
    "cap_allotment_letter",
    "family_declaration",
    "attendance_certificate",
    "father_death_certificate",
    "guardian_certificate",
    "affidavit",
    "pan_card",
    "ex_serviceman_certificate",
    "freedom_fighter_certificate",
    "vidyaniketan_entitlement_card",
]
DOC_FIELDS.update({t: ["name", "issue_date"] for t in SUPPORTING_TYPES if t not in DOC_FIELDS})
# Read and shown for checking (and for application forms), but not an eligibility value:
# kept out of the profile and of the "missing values" prompts.
DOCUMENT_ONLY_FIELDS = {"certificate_number"}
for _type in (
    "income_certificate",
    "caste_certificate",
    "caste_validity_certificate",
    "domicile_certificate",
    "non_creamy_layer_certificate",
    "ews_certificate",
):
    DOC_FIELDS[_type].append("certificate_number")
ALL_FIELDS = sorted({f for fields in DOC_FIELDS.values() for f in fields})

# Printed labels, most specific first ("Father's Name" before "Name").
LABELS: list[tuple[str, str]] = [
    ("father_name", r"father'?s?\s*name|father|वडिलांचे\s*नाव|पिता\s*का\s*नाम"),
    (
        "annual_family_income",
        r"annual\s*(?:family\s*)?income(?:\s*of\s*family)?|total\s*(?:annual\s*)?income|income|एकूण\s*उत्पन्न|वार्षिक\s*उत्पन्न|उत्पन्न|वार्षिक\s*आय|कुल\s*आय",
    ),
    ("financial_year", r"financial\s*year|f\.?\s?y\.?|आर्थिक\s*वर्ष|वित्तीय\s*वर्ष"),
    ("date_of_birth", r"date\s*of\s*birth|d\.?\s?o\.?\s?b\.?|birth\s*date|जन्म\s*तारीख|जन्म\s*तिथि"),
    (
        "certificate_number",
        r"certificate\s*no\.?|cert\.?\s*no\.?|certificate\s*number|प्रमाणपत्र\s*क्र(?:मांक|\.)?|दाखला\s*क्र\.?|प्रमाण\s*पत्र\s*क्र(?:मांक|\.)?",
    ),
    (
        "issue_date",
        r"date\s*of\s*[il1|]ssue|[il1|]ssue\s*date|[il1|]ssued\s*on|दिनांक|जारी\s*दिनांक",
    ),
    ("expiry_date", r"valid\s*(?:until|upto|up\s*to|till)|expiry\s*date|वैधता|वैध\s*दिनांक"),
    ("aadhaar_last4", r"aadhaar\s*(?:no\.?|number)|आधार\s*क्रमांक|आधार\s*संख्या"),
    (
        "disability_percentage",
        r"(?:percentage\s*of\s*)?disability(?:\s*percentage)?|दिव्यांग\s*टक्केवारी",
    ),
    (
        "qualification_level",
        r"qualification(?:\s*level|\s*type)?|exam(?:ination)?(?:\s*level|\s*name)?|परीक्षा|शैक्षणिक\s*स्तर",
    ),
    ("school_board", r"(?:school\s*)?board(?:\s*name)?|मंडळ|बोर्ड"),
    ("university", r"university(?:\s*name)?|विद्यापीठ|विश्वविद्यालय"),
    (
        "last_exam_passing_year",
        r"(?:year\s*of\s*passing|passing\s*year|exam\s*year)|उत्तीर्ण\s*वर्ष",
    ),
    ("current_semester", r"(?:current\s*)?semester|sem\.?|सत्र"),
    ("latest_sgpa", r"(?:latest\s*)?sgpa"),
    ("latest_cgpa", r"(?:latest\s*|overall\s*)?cgpa"),
    ("marks_obtained", r"marks\s*obtained|obtained\s*marks|प्राप्त\s*गुण"),
    ("total_marks", r"(?:total|maximum|max\.?)\s*marks|एकूण\s*गुण"),
    ("result_status", r"result(?:\s*status)?|निकाल|परिणाम"),
    (
        "previous_marks_percentage",
        r"(?:(?:semester|aggregate|final|overall|grand\s*total|marks)\s+)*percentage(?:\s*of\s*marks)?|(?:%|percent)\s*marks|टक्केवारी|प्रतिशत",
    ),
    # "type" is required: a bonafide certificate also has an "Institution: <college name>"
    # row, which is the name, not the type (regression found by the J6 evaluation run).
    ("institution_type", r"type\s*of\s*institution|institution\s*type|संस्थेचा\s*प्रकार"),
    # The college / institute name ("Institution: Demo College"). After institution_type,
    # so "Institution Type: Aided" stays the type. Never "School Board" (needs a separator).
    (
        "institution_name",
        r"name\s*of\s*(?:the\s*)?(?:institution|institute|college|school)|(?:institution|institute|college|school)(?:'?s)?(?:\s*name)?|महाविद्यालयाचे\s*नाव|संस्थेचे\s*नाव|महाविद्यालय|संस्थान\s*का\s*नाम|महाविद्यालय\s*का\s*नाम",
    ),
    ("admission_type", r"(?:type\s*of\s*)?admission(?:\s*type)?|प्रवेश\s*प्रकार"),
    ("is_hosteller", r"hostel\s*resident|staying\s*in\s*hostel|वसतिगृह"),
    ("domicile_state", r"domicile(?:\s*state)?|अधिवास|निवास\s*राज्य"),
    ("course", r"course(?:\s*name)?|programme|अभ्यासक्रम|पाठ्यक्रम"),
    ("course_year", r"(?:course\s*)?year(?:\s*of\s*study)?|वर्ष"),
    ("category", r"(?:caste\s*)?category|प्रवर्ग|वर्ग|श्रेणी"),
    ("caste", r"(?:sub[- ]?)?caste|जात|जाति"),
    ("district", r"district|dist\.?|जिल्हा|जिला"),
    ("gender", r"gender|sex|लिंग"),
    (
        "name",
        r"(?:(?:student|applicant|candidate|beneficiary)(?:'?s)?\s*|full\s*)?name(?:\s*of\s*(?:student|applicant|candidate))?|नाव|नाम",
    ),
]
# A label must be followed by ":" or "-" (OCR may add a "." or drop spaces), so a
# title row like "CASTE CERTIFICATE" is not read as "Caste: CERTIFICATE".
_SEPARATOR = r"\s*\.?\s*[:;\-–]\s*"
_LABEL_RES = [
    (f, re.compile(rf"^\s*(?:\d+[.)]\s*)?(?:{p}){_SEPARATOR}(?P<value>.+)$", re.I))
    for f, p in LABELS
]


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


class ReadField(BaseModel):
    """A value Gemini read: like FoundField, but it may come from the image only."""

    model_config = ConfigDict(extra="forbid")
    name: str
    text: str = Field(description="The value exactly as printed, original script")
    row: int = Field(description="[n] of the OCR row containing this text, or -1")
    page: int = Field(default=1, description="Page number, 1 = first image")
    confidence: float = Field(ge=0, le=1)


class ReadDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_type: str = Field(description="One of the listed types, or unknown")
    readable: bool = Field(description="False if the main values cannot be read")
    language: str = Field(description="mr, hi, en or mixed")
    fields: list[ReadField]


class DocExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_type: str = Field(description="One of the listed types, or unknown")
    fields: list[FoundField]


# Marksheet titles that name the exam / board without a "Label:" (real SSC, HSC and MSBTE
# marksheets). Spaces are optional: OCR often joins the words of an all-caps title
# ("SECONDARYSCHOOLCERTIFICATEEXAMINATION"). Used only when no labelled row gave the
# value. The text kept is the matched words, so it is grounded in its row like any other.
_MARKSHEET_TITLES: list[tuple[str, re.Pattern[str]]] = [
    (
        "qualification_level",
        re.compile(
            r"higher\s*secondary\s*(?:school\s*)?certificate|secondary\s*school\s*certificate"
            r"|board\s*of\s*technical\s*education|उच्च\s*माध्यमिक\s*(?:शालांत\s*)?प्रमाणपत्र"
            r"|माध्यमिक\s*शालांत\s*प्रमाणपत्र",
            re.I,
        ),
    ),
    (
        "school_board",
        re.compile(
            # "EDUCATION" is optional: a long title is often cut at the image edge.
            r"(?:maharashtra\s*state|central)\s*board\s*of\s*(?:secondary(?:\s*and\s*higher"
            r"\s*secondary)?|technical)(?:\s*education)?"
            r"|council\s*for\s*the\s*indian\s*school\s*certificate\s*examinations?",
            re.I,
        ),
    ),
]

_AGGREGATE_HINT = re.compile(r"aggregate|final|overall|grand\s*total|एकूण|कुल", re.I)
_SEMESTER_HINT = re.compile(r"semester|\bsem\b|credit|sgpa", re.I)


def regex_find(rows: list[tuple[int, str]], doc_type: str | None) -> list[FoundField]:
    """Label patterns on each row. Only fields this document type can provide."""
    allowed = set(DOC_FIELDS.get(doc_type or "", ALL_FIELDS))
    found: dict[str, FoundField] = {}
    pct_candidates: list[tuple[int, str, str]] = []
    for index, text in rows:
        for name, pattern in _LABEL_RES:
            match = pattern.match(text)
            if not match:
                continue
            if name == "previous_marks_percentage" and name in allowed:
                pct_candidates.append((index, text, match.group("value").strip()))
                break
            if name in allowed and name not in found:  # first occurrence wins
                found[name] = FoundField(
                    name=name, text=match.group("value").strip(), row=index, confidence=0.9
                )
            break  # a row has one label: the most specific one that matched
    if doc_type == "marksheet":
        for name, title in _MARKSHEET_TITLES:
            if name in found or name not in allowed:
                continue
            for index, text in rows:
                hit = title.search(text)
                if hit:
                    found[name] = FoundField(
                        name=name, text=hit.group(0), row=index, confidence=0.8
                    )
                    break
    if pct_candidates:
        agg = [c for c in pct_candidates if _AGGREGATE_HINT.search(c[1])]
        non_sem = [c for c in pct_candidates if not _SEMESTER_HINT.search(c[1])]
        chosen = (agg or non_sem or pct_candidates)[0]
        # Flag for student confirmation if multiple percentages exist without an aggregate label.
        ambiguous = len({c[2] for c in pct_candidates}) > 1 and not agg
        found["previous_marks_percentage"] = FoundField(
            name="previous_marks_percentage",
            text=chosen[2],
            row=chosen[0],
            confidence=0.65 if ambiguous else 0.9,
        )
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


def gemini_read(
    rows: list[Row], doc_type: str | None, client: LLMClient, images: list[Attachment]
) -> ReadDocument:
    return client.generate(
        GEMINI_PROMPT,
        ReadDocument,
        variables={
            "doc_types": ", ".join(DOC_TYPES),
            "fields": "\n".join(f"   - {t}: {', '.join(f)}" for t, f in DOC_FIELDS.items()),
            "doc_type": doc_type or "unknown",
            "document": format_rows(rows) or "(the OCR found no text: read the image)",
        },
        untrusted={"document"},
        prompt_version=GEMINI_PROMPT_VERSION,
        attachments=images,
    )


# ------------------------------------------------------------------ result


@dataclass
class FieldValue:
    name: str
    value: Normalised
    raw_text: str
    confidence: float
    page: int
    bbox: Box | None  # None: read from the image only (no OCR row to point at)
    method: str


@dataclass
class ExtractionResult:
    doc_type: str | None
    type_confidence: float
    type_method: str | None
    method: str
    fields: list[FieldValue] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # LLM values not found in their row
    # Which reader ran and why it fell back (stored on the document, shown to the student).
    info: dict[str, Any] = field(default_factory=dict)


def _squash(text: str) -> str:
    return re.sub(r"[\s,]+", "", text).lower()


def build_fields(
    found: list[FoundField] | list[ReadField],
    rows: list[Row],
    doc_type: str | None,
    method: str,
    image_only_ok: bool = False,
    page_count: int = 1,
) -> tuple[list[FieldValue], list[str]]:
    """Ground each found value in its row, attach the row's box, normalise.

    `image_only_ok` (Gemini vision): a value not found in the OCR row it names (row -1,
    or a row the OCR could not read) is kept as method "<method>_image", without a box and
    with capped confidence; the student must check it against the preview. Otherwise
    (text only) such a value is dropped (hallucinated or mis-pointed).
    """
    allowed = set(DOC_FIELDS.get(doc_type or "", ALL_FIELDS))
    values: list[FieldValue] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item.name not in allowed or item.name in seen:
            continue
        text = mask_aadhaar(item.text).strip()  # defence in depth (rule 6)
        if not text:
            continue
        grounded = 0 <= item.row < len(rows) and _squash(text) in _squash(rows[item.row].text)
        # With page images, an ungrounded value (row -1, or a row the Latin-only OCR
        # garbled) is the AI's reading of the image: kept, but marked image-only.
        if not grounded and not image_only_ok:
            dropped.append(item.name)
            continue
        seen.add(item.name)
        if grounded:
            row = rows[item.row]
            confidence = round(min(item.confidence, row.confidence), 3)
            page, box, how = row.page, row.box, method
        else:
            confidence = round(min(item.confidence, IMAGE_ONLY_CAP), 3)
            page = min(max(getattr(item, "page", 1), 1), max(page_count, 1))
            box, how = None, f"{method}_image"
        item = item.model_copy(update={"text": text})
        if item.name == "course":
            level, stream = parse_course(item.text)
            for name, value in (("course_level", level), ("course_stream", stream)):
                values.append(
                    FieldValue(name, value, item.text, confidence if value else 0.3, page, box, how)
                )
            continue
        normalised = normalise(item.name, item.text)
        if (
            doc_type == "marksheet"
            and item.name == "previous_marks_percentage"
            and grounded
            and _SEMESTER_HINT.search(rows[item.row].text)
            and not _AGGREGATE_HINT.search(rows[item.row].text)
        ):
            confidence = min(confidence, 0.65)
        values.append(
            FieldValue(
                item.name,
                normalised,
                item.text,
                confidence if normalised is not None else 0.3,
                page,
                box,
                how,
            )
        )
    return values, dropped


def _fallback(
    rows: list[Row],
    doc_type: str | None,
    type_confidence: float,
    type_method: str | None,
    info: dict[str, Any],
    code: str,
) -> ExtractionResult:
    """The AI gave no usable answer: read with the offline label patterns instead."""
    found = regex_find([(r.index, r.text) for r in rows], doc_type)
    fields, dropped = build_fields(found, rows, doc_type, "regex")
    info = {**info, "reader": "local", "fallback": code}
    return ExtractionResult(doc_type, type_confidence, type_method, "regex", fields, dropped, info)


def extract_document(
    pages: list[OcrPage],
    client: LLMClient | None = None,
    use_llm: bool = True,
    doc_type: str | None = None,
    images: list[Attachment] | None = None,
) -> ExtractionResult:
    """Classify (unless `doc_type` is given by the user) and extract fields.

    `images` set = the Gemini reader (with `client` a Gemini LLMClient); an empty list
    means Gemini on the OCR text only (e.g. Aadhaar, whose image is never sent).
    """
    rows = to_rows(pages)
    type_method: str | None = "user" if doc_type else None
    type_confidence = 1.0 if doc_type else 0.0
    best_keyword_score = 0
    if doc_type is None:
        guess = classify("\n".join(r.text for r in rows))
        if guess.doc_type:
            doc_type, type_confidence, type_method = guess.doc_type, guess.confidence, "keywords"
            best_keyword_score = guess.scores.get(guess.doc_type, 0)
    if not use_llm:
        found = regex_find([(r.index, r.text) for r in rows], doc_type)
        fields, dropped = build_fields(found, rows, doc_type, "regex")
        local = {"reader": "local", "vision": False, "fallback": None}
        return ExtractionResult(
            doc_type, type_confidence, type_method, "regex", fields, dropped, local
        )

    if images is not None and client is not None:
        gem_info: dict[str, Any] = {"reader": "gemini", "vision": bool(images), "fallback": None}
        try:
            read = gemini_read(rows, doc_type, client, images)
        except LLMUnavailableError as exc:
            return _fallback(rows, doc_type, type_confidence, type_method, gem_info, exc.code)
        except LLMOutputError:
            return _fallback(
                rows, doc_type, type_confidence, type_method, gem_info, "invalid_output"
            )
        gem_info.update(language=read.language, readable=read.readable)
        # Gemini's type is used when the keywords found nothing, or found only weak/single-hit
        # words (e.g. a Marathi title the keyword list lacks, or a single keyword mention).
        # A strong multi-keyword match or the student's own choice is never overridden.
        weak = type_method == "keywords" and (
            type_confidence <= 0.7 or (bool(images) and best_keyword_score < 6)
        )
        if (doc_type is None or weak) and read.doc_type in DOC_FIELDS and read.doc_type != doc_type:
            doc_type, type_confidence, type_method = read.doc_type, 0.6, "llm"
        fields, dropped = build_fields(
            read.fields,
            rows,
            doc_type,
            "gemini",
            image_only_ok=bool(images),
            page_count=max(len(pages), 1),
        )
        if not fields:
            # Partial/empty answer (e.g. "not readable"): the label patterns may still
            # find something in the OCR text. The student is told either way.
            return _fallback(rows, doc_type, type_confidence, type_method, gem_info, "no_fields")
        return ExtractionResult(
            doc_type, type_confidence, type_method, "gemini", fields, dropped, gem_info
        )

    info: dict[str, Any] = {"reader": "local", "vision": False, "fallback": None}
    try:
        result = llm_find(rows, doc_type, client or default_client())
    except LLMUnavailableError as exc:
        return _fallback(rows, doc_type, type_confidence, type_method, info, exc.code)
    except LLMOutputError:
        return _fallback(rows, doc_type, type_confidence, type_method, info, "invalid_output")
    if doc_type is None and result.doc_type in DOC_FIELDS:
        # Keywords found nothing: the LLM's guess is used, with lower confidence.
        doc_type, type_confidence, type_method = result.doc_type, 0.6, "llm"
    fields, dropped = build_fields(result.fields, rows, doc_type, "llm")
    return ExtractionResult(doc_type, type_confidence, type_method, "llm", fields, dropped, info)
