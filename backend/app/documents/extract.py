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
# Bare label at start of row (no colon) with value after whitespace, or alone on a row
_BARE_LABEL_ONLY_RES = [
    (f, re.compile(rf"^\s*(?:\d+[.)]\s*)?(?:{p})\s*$", re.I)) for f, p in LABELS
]
_SPACE_LABEL_RES = [
    (f, re.compile(rf"^\s*(?:\d+[.)]\s*)?(?:{p})\s+(?P<value>.+)$", re.I)) for f, p in LABELS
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

_AADHAAR_DOB = re.compile(
    r"(?:d\.?\s*o\.?\s*b\.?|date\s*of\s*birth|birth\s*date|year\s*of\s*birth)\s*[:;\-–]?\s*"
    r"(\d{1,2}[/\-.]\d{1,2}[/\-.](?:19|20)\d{2}|(?:19|20)\d{2})",
    re.I,
)
_AADHAAR_GENDER = re.compile(r"\b(female|male|transgender)\b", re.I)
_AADHAAR_MASKED_NUM = re.compile(r"(?:XXXX\s+XXXX\s+)(\d{4})\b")
_AADHAAR_NAME_NOISE = re.compile(
    r"government|india|uidai|unique|identification|authority|issue\s*date|aadhaar|dob|male|female",
    re.I,
)

_DATE_IN_TEXT = re.compile(
    r"((?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2}|"
    r"\b\d{1,2}[/\-.]\d{1,2}[/\-.](?:19|20)\d{2}\b|"
    r"\b\d{1,2}[-\s](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-\s](?:19|20)\d{2}\b)",
    re.I,
)
_COURSE_YEAR_PROSE = re.compile(
    r"\b(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+year\b", re.I
)
_COURSE_PROSE = re.compile(
    r"\b(bachelor\s+of\s+[a-z]+(?:\s+in\s+[a-z\s]+)?|"
    r"master\s+of\s+[a-z]+(?:\s+in\s+[a-z\s]+)?|"
    r"diploma\s+in\s+[a-z\s]+|"
    r"b\.?\s*tech\b(?:\s+in\s+[a-z\s]+)?|"
    r"m\.?\s*tech\b(?:\s+in\s+[a-z\s]+)?|"
    r"b\.?\s*e\.?\b(?:\s+in\s+[a-z\s]+)?|"
    r"b\.?\s*sc\b|b\.?\s*com\b|b\.?\s*a\.?\b)",
    re.I,
)
_FY_ONLY = re.compile(r"^(?:19|20)\d{2}\s*[-–]\s*(?:20)?\d{2}\.?$")
_INSTITUTE_PROSE = re.compile(
    r"\b((?:[A-Z][A-Za-z&.,'\-]+\s+){1,5}"
    r"(?:Institute\s+of\s+Technology|Engineering\s+College|College\s+of\s+Engineering|"
    r"College\s+of\s+[A-Z][A-Za-z]+|Polytechnic|Mahavidyalaya|Junior\s+College))\b"
)
_FY_IN_TEXT = re.compile(r"\b(20\d{2}\s*[-–]\s*(?:20)?\d{2})\b")
_TABLE_AMOUNT = re.compile(r"\b(\d{1,2}(?:,\d{2})*,\d{3}|\d{4,7})\b")
_DISTRICTS_RE = re.compile(
    r"\b(pune|mumbai|nagpur|nashik|aurangabad|thane|solapur|kolhapur|satara|sangli|"
    r"latur|nanded|amravati|akola|jalgaon|ahmednagar|ahilyanagar|raigad|ratnagiri|"
    r"sindhudurg|palghar|dhule|nandurbar|beed|osmanabad|dharashiv|parbhani|hingoli|"
    r"jalna|buldhana|washim|yavatmal|wardha|bhandara|gondia|chandrapur|gadchiroli)\b",
    re.I,
)
_INCOME_PROSE = re.compile(
    r"(?:annual\s+(?:family\s+)?income|total\s+income|income\s+(?:of|is|was)|rs\.?|inr|₹)"
    r"[^0-9\n]{0,25}([\d,]{4,10}(?:\.\d+)?)\s*(?:/-)?",
    re.I,
)
_CERT_NAME_PROSE = re.compile(
    r"certif\w*\s+that\s*(?:shri\.?|smt\.?|kum\.?|ku\.?|mr\.?|ms\.?)?\s*"
    r"([A-Za-z][A-Za-z\s]{2,50}?)"
    r"(?=\s*(?:son|daughter|wife|s/o|d/o|w/o|of\s+village|residing|,|$)|"
    r"(?:Daughter|Son|Wife)\s+of)",
    re.I,
)
_FATHER_PROSE = re.compile(
    r"(?:son|daughter|s/o|d/o)\s*(?:of\s*)?(?:shri\.?|mr\.?)?\s*"
    r"([A-Za-z][A-Za-z\s]{2,50}?)"
    r"(?=\s*(?:of\s+village|residing|taluka|tehsil|,|$))",
    re.I,
)
_CASTE_BEFORE_WORD = re.compile(
    r"(?:belongs\s+to\s+(?:the\s+)?|^\s*)([A-Za-z][A-Za-z\-]{2,25})\s+caste\b",
    re.I,
)
_CASTE_SKIP_WORDS = {"scheduled", "backward", "other", "special", "their", "same", "sub", "the"}
_CASTE_PHRASES: list[tuple[str, re.Pattern[str]]] = [
    ("SEBC", re.compile(r"socially\s+and\s+educationally\s+backward|\bsebc\b", re.I)),
    ("OBC", re.compile(r"other\s+backward\s+class|\bobc\b", re.I)),
    ("VJNT", re.compile(r"vimukta\s+jati|nomadic\s+tribe|\bvjnt\b|\bnt-[a-d]\b", re.I)),
    ("SBC", re.compile(r"special\s+backward\s+class|\bsbc\b", re.I)),
    ("EWS", re.compile(r"economically\s+weaker\s+section|\bews\b", re.I)),
    ("SC", re.compile(r"scheduled\s+caste", re.I)),
    ("ST", re.compile(r"scheduled\s+tribe", re.I)),
]
_PCT_INLINE = re.compile(r"\b(\d{2,3}(?:\.\d{1,2})?)\s*%")
_PCT_CONTEXT = re.compile(r"percent|aggregate|total|marks|result|grand|score", re.I)
_MARKS_RATIO = re.compile(r"\b(\d{2,4})\s*/\s*(\d{2,4})\b")
_SGPA_INLINE = re.compile(r"\bsgpa\b[^0-9\n]{0,10}(\d{1,2}(?:\.\d{1,2})?)", re.I)
_CGPA_INLINE = re.compile(r"\bcgpa\b[^0-9\n]{0,10}(\d{1,2}(?:\.\d{1,2})?)", re.I)
_RESULT_INLINE = re.compile(
    r"\b(PASS(?:ED)?|FAIL(?:ED)?|FIRST\s+CLASS(?:\s+WITH\s+DISTINCTION)?|DISTINCTION|SECOND\s+CLASS)\b",
    re.I,
)
_PASSING_MONTH_YEAR = re.compile(
    r"\b(?:jan|feb|mar|march|apr|april|may|jun|june|jul|july|aug|sep|oct|nov|dec)"
    r"[a-z]*[\s,\-]+(20\d{2}|19\d{2})\b",
    re.I,
)
_BOARD_UNI_PROSE = re.compile(
    r"(?:maharashtra\s+state\s+board[^,\n]*|central\s+board\s+of\s+secondary\s+education|"
    r"msbte|savitribai\s+phule\s+pune\s+university|university\s+of\s+[a-z]+|"
    r"[a-z]+\s+university)",
    re.I,
)


def _is_any_label(text: str) -> bool:
    return any(p.match(text) for _, p in _LABEL_RES) or any(
        p.match(text) for _, p in _BARE_LABEL_ONLY_RES
    )


def _prose_fallback(
    rows: list[tuple[int, str]],
    doc_type: str | None,
    allowed: set[str],
    found: dict[str, FoundField],
    pct_candidates: list[tuple[int, str, str]],
) -> None:
    """Fallback patterns for real-world certificates & marksheets lacking clean 'Label: Value'."""
    for index, text in rows:
        compact = re.sub(r"\s+", "", text)
        if (
            "issue_date" in allowed
            and "issue_date" not in found
            and re.search(r"date|दिनांक", text, re.I)
        ):
            dm = _DATE_IN_TEXT.search(text)
            if dm:
                found["issue_date"] = FoundField(
                    name="issue_date", text=dm.group(1), row=index, confidence=0.75
                )
        if (
            doc_type in ("income_certificate", "ews_certificate", "non_creamy_layer_certificate")
            and "financial_year" in allowed
            and "financial_year" not in found
        ):
            fym = _FY_IN_TEXT.search(text)
            if fym:
                found["financial_year"] = FoundField(
                    name="financial_year", text=fym.group(1), row=index, confidence=0.75
                )
        if (
            doc_type in ("income_certificate", "ews_certificate")
            and "annual_family_income" in allowed
            and "annual_family_income" not in found
        ):
            im = _INCOME_PROSE.search(text)
            if im:
                found["annual_family_income"] = FoundField(
                    name="annual_family_income", text=im.group(1), row=index, confidence=0.75
                )
        if "district" in allowed and "district" not in found:
            distm = _DISTRICTS_RE.search(text)
            if distm:
                found["district"] = FoundField(
                    name="district", text=distm.group(1).title(), row=index, confidence=0.75
                )
        if "name" in allowed and "name" not in found:
            nm = _CERT_NAME_PROSE.search(text)
            if nm:
                found["name"] = FoundField(
                    name="name", text=nm.group(1).strip(), row=index, confidence=0.75
                )
        if "father_name" in allowed and "father_name" not in found:
            fm = _FATHER_PROSE.search(text)
            if fm:
                found["father_name"] = FoundField(
                    name="father_name", text=fm.group(1).strip(), row=index, confidence=0.75
                )
        if "caste" in allowed and "caste" not in found:
            cm_word = _CASTE_BEFORE_WORD.search(text)
            if cm_word and cm_word.group(1).lower() not in _CASTE_SKIP_WORDS:
                found["caste"] = FoundField(
                    name="caste", text=cm_word.group(1).strip(), row=index, confidence=0.75
                )
        if "course_year" in allowed and "course_year" not in found:
            cym = _COURSE_YEAR_PROSE.search(text)
            if cym:
                found["course_year"] = FoundField(
                    name="course_year", text=cym.group(0).strip(), row=index, confidence=0.8
                )
        if "course" in allowed and "course" not in found:
            cm_course = _COURSE_PROSE.search(text)
            if cm_course:
                found["course"] = FoundField(
                    name="course", text=cm_course.group(1).strip(), row=index, confidence=0.8
                )
        if "institution_name" in allowed and "institution_name" not in found:
            instm = _INSTITUTE_PROSE.search(text)
            if instm:
                found["institution_name"] = FoundField(
                    name="institution_name",
                    text=instm.group(1).strip(),
                    row=index,
                    confidence=0.75,
                )
        if (
            doc_type
            in (
                "caste_certificate",
                "caste_validity_certificate",
                "non_creamy_layer_certificate",
            )
            and "category" in allowed
            and "category" not in found
        ):
            for cat, pat in _CASTE_PHRASES:
                if pat.search(text) or (cat == "SEBC" and "backwardcategory" in compact.lower()):
                    found["category"] = FoundField(
                        name="category", text=cat, row=index, confidence=0.8
                    )
                    break
        if doc_type == "marksheet":
            if "previous_marks_percentage" in allowed and "previous_marks_percentage" not in found:
                pm = _PCT_INLINE.search(text)
                if pm and _PCT_CONTEXT.search(text):
                    pct_candidates.append((index, text, pm.group(1)))
            if (
                "marks_obtained" in allowed
                and _PCT_CONTEXT.search(text)
            ):
                rm = _MARKS_RATIO.search(text)
                if rm and int(rm.group(1)) <= int(rm.group(2)):
                    if "marks_obtained" not in found:
                        found["marks_obtained"] = FoundField(
                            name="marks_obtained", text=rm.group(1), row=index, confidence=0.75
                        )
                    if "total_marks" in allowed and (
                        "total_marks" not in found or "/" in found["total_marks"].text
                    ):
                        found["total_marks"] = FoundField(
                            name="total_marks", text=rm.group(2), row=index, confidence=0.75
                        )
            if "latest_sgpa" in allowed and "latest_sgpa" not in found:
                sm = _SGPA_INLINE.search(text)
                if sm:
                    found["latest_sgpa"] = FoundField(
                        name="latest_sgpa", text=sm.group(1), row=index, confidence=0.8
                    )
            if "latest_cgpa" in allowed and "latest_cgpa" not in found:
                cm = _CGPA_INLINE.search(text)
                if cm:
                    found["latest_cgpa"] = FoundField(
                        name="latest_cgpa", text=cm.group(1), row=index, confidence=0.8
                    )
            if "result_status" in allowed and "result_status" not in found:
                resm = _RESULT_INLINE.search(text)
                if resm:
                    found["result_status"] = FoundField(
                        name="result_status", text=resm.group(1), row=index, confidence=0.75
                    )
            if "last_exam_passing_year" in allowed and "last_exam_passing_year" not in found:
                ym = _PASSING_MONTH_YEAR.search(text)
                if ym:
                    found["last_exam_passing_year"] = FoundField(
                        name="last_exam_passing_year", text=ym.group(1), row=index, confidence=0.75
                    )
            if "school_board" in allowed and "school_board" not in found:
                bm = _BOARD_UNI_PROSE.search(text)
                if bm and "university" not in bm.group(0).lower():
                    found["school_board"] = FoundField(
                        name="school_board", text=bm.group(0).strip(), row=index, confidence=0.75
                    )
            if "university" in allowed and "university" not in found:
                um = _BOARD_UNI_PROSE.search(text)
                if um and "university" in um.group(0).lower():
                    found["university"] = FoundField(
                        name="university", text=um.group(0).strip(), row=index, confidence=0.75
                    )

    # Aadhaar fallback: bilingual "e/DOB:03/04/2007", "F/Female", "XXXX XXXX 4694", name above DOB
    if doc_type == "aadhaar":
        dob_pos: int | None = None
        for pos, (index, text) in enumerate(rows):
            if "date_of_birth" in allowed and "date_of_birth" not in found:
                dm = _AADHAAR_DOB.search(text)
                if dm:
                    found["date_of_birth"] = FoundField(
                        name="date_of_birth", text=dm.group(1), row=index, confidence=0.8
                    )
                    dob_pos = pos
            if "gender" in allowed and "gender" not in found:
                gm = _AADHAAR_GENDER.search(text)
                if gm:
                    found["gender"] = FoundField(
                        name="gender", text=gm.group(1).title(), row=index, confidence=0.8
                    )
            if "aadhaar_last4" in allowed and "aadhaar_last4" not in found:
                am = _AADHAAR_MASKED_NUM.search(text)
                if am:
                    found["aadhaar_last4"] = FoundField(
                        name="aadhaar_last4", text=am.group(1), row=index, confidence=0.85
                    )
        if "name" in allowed and "name" not in found and dob_pos is not None:
            for back in range(dob_pos - 1, max(-1, dob_pos - 3), -1):
                cand_idx, cand_txt = rows[back]
                cleaned = cand_txt.strip()
                if (
                    re.match(r"^[A-Za-z][A-Za-z.\s]{3,50}$", cleaned)
                    and len(cleaned.split()) >= 2
                    and not _AADHAAR_NAME_NOISE.search(cleaned)
                ):
                    found["name"] = FoundField(
                        name="name", text=cleaned, row=cand_idx, confidence=0.75
                    )
                    break

    # Income table fallback: financial year row (e.g. 2025-2026) followed by amount (e.g. 75,000)
    if (
        doc_type in ("income_certificate", "ews_certificate")
        and "annual_family_income" in allowed
        and "annual_family_income" not in found
    ):
        for pos, (_index, text) in enumerate(rows):
            if not _FY_IN_TEXT.search(text):
                continue
            for look_idx in range(pos, min(pos + 3, len(rows))):
                r_index, r_text = rows[look_idx]
                cleaned = _FY_IN_TEXT.sub("", r_text)
                for amt_m in _TABLE_AMOUNT.finditer(cleaned):
                    raw_amt = amt_m.group(1)
                    val = int(raw_amt.replace(",", ""))
                    if 1000 <= val <= 5000000 and not (2000 <= val <= 2099):
                        found["annual_family_income"] = FoundField(
                            name="annual_family_income",
                            text=raw_amt,
                            row=r_index,
                            confidence=0.7,
                        )
                        break
                if "annual_family_income" in found:
                    break
            if "annual_family_income" in found:
                break


_TITLE_NOISE = re.compile(
    r"^(?:certificate|marksheet|mark\s*sheet|card|receipt|letter|statement|form)\b", re.I
)


def regex_find(rows: list[tuple[int, str]], doc_type: str | None) -> list[FoundField]:
    """Label patterns on each row. Only fields this document type can provide."""
    allowed = set(DOC_FIELDS.get(doc_type or "", ALL_FIELDS))
    found: dict[str, FoundField] = {}
    pct_candidates: list[tuple[int, str, str]] = []
    # Pass 1: exact "Label: Value" / "Label - Value" rows (highest priority)
    matched_rows: set[int] = set()
    for pos, (index, text) in enumerate(rows):
        for name, pattern in _LABEL_RES:
            match = pattern.match(text)
            if not match:
                continue
            matched_rows.add(pos)
            if name == "previous_marks_percentage" and name in allowed:
                pct_candidates.append((index, text, match.group("value").strip()))
                break
            if name in allowed and name not in found:  # first occurrence wins
                found[name] = FoundField(
                    name=name, text=match.group("value").strip(), row=index, confidence=0.9
                )
            break  # a row has one label: the most specific one that matched

    # Pass 2: space-separated "Label Value" (no colon) and vertical "Label\nValue"
    for pos, (index, text) in enumerate(rows):
        if pos in matched_rows:
            continue
        matched_here = False
        for name, pattern in _SPACE_LABEL_RES:
            match = pattern.match(text)
            if not match:
                continue
            val = match.group("value").strip()
            if _TITLE_NOISE.match(val):
                continue
            if name == "course_year" and _FY_ONLY.match(val):
                continue
            if name == "previous_marks_percentage" and name in allowed:
                pct_candidates.append((index, text, val))
                matched_here = True
                break
            if name in allowed and name not in found and not _is_any_label(val):
                found[name] = FoundField(name=name, text=val, row=index, confidence=0.8)
                matched_here = True
            break
        if matched_here or pos + 1 >= len(rows):
            continue
        next_index, next_text = rows[pos + 1]
        if next_text.strip() and not _is_any_label(next_text):
            for name, pattern in _BARE_LABEL_ONLY_RES:
                if pattern.match(text) and name in allowed and name not in found:
                    if name == "previous_marks_percentage":
                        pct_candidates.append((next_index, text, next_text.strip()))
                    else:
                        found[name] = FoundField(
                            name=name, text=next_text.strip(), row=next_index, confidence=0.75
                        )
                    break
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
    _prose_fallback(rows, doc_type, allowed, found, pct_candidates)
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
