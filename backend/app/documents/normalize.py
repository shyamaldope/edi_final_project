"""Turn values as printed on a certificate into profile values (SPEC F2).

"Rs. 2,40,000/-" -> 240000, "15/06/2005" -> "2005-06-15",
"Scheduled Caste (SC)" -> "SC", "B.E. (Engineering)" -> course_level "ug" +
course_stream "engineering". Each function returns None when it cannot read the
value; the field is then kept with value None so the user is asked to type it.

This is deterministic code, not the LLM: the LLM (or the regex baseline) only
says WHERE a value is printed; this module decides what it means.
"""

import re
from datetime import date
from typing import Any

from app.core.pii import last4

Normalised = str | int | float | bool | None

GENDERS = {
    "female": "female",
    "f": "female",
    "male": "male",
    "m": "male",
    "transgender": "transgender",
    "t": "transgender",
}

# Longest phrases first: "other backward class" must win over "other".
CATEGORY_WORDS = [
    ("scheduled caste", "SC"),
    ("scheduled tribe", "ST"),
    ("other backward", "OBC"),
    ("vimukta jati", "VJNT"),
    ("nomadic tribe", "VJNT"),
    ("special backward", "SBC"),
    ("socially and educationally backward", "SEBC"),
    ("economically weaker", "EWS"),
    ("vjnt", "VJNT"),
    ("vj/nt", "VJNT"),
    ("nt-", "VJNT"),
    ("sebc", "SEBC"),
    ("sbc", "SBC"),
    ("obc", "OBC"),
    ("ews", "EWS"),
    ("sc", "SC"),
    ("st", "ST"),
    ("open", "OPEN"),
    ("general", "OPEN"),
]

# Course name -> (level, stream). Checked in order; first match wins.
COURSES: list[tuple[str, str | None, str | None]] = [
    (r"\bph\.?\s?d\b", "phd", None),
    (r"\bdiploma\b|\bpolytechnic\b", "diploma", "engineering"),
    (r"\bm\.?\s?tech\b|\bm\.?\s?e\.?\b", "pg", "engineering"),
    (r"\bb\.?\s?tech\b|\bb\.?\s?e\.?\b(?!\w)|\bengineering\b", "ug", "engineering"),
    (r"\bm\.?\s?b\.?\s?b\.?\s?s\b|\bb\.?\s?d\.?\s?s\b|\bmedical\b", "ug", "medical"),
    (r"\bm\.?\s?pharm", "pg", "pharmacy"),
    (r"\bb\.?\s?pharm|\bpharmacy\b", "ug", "pharmacy"),
    (r"\bm\.?\s?sc\b", "pg", "science"),
    (r"\bb\.?\s?sc\b", "ug", "science"),
    (r"\bm\.?\s?com\b", "pg", "commerce"),
    (r"\bb\.?\s?com\b", "ug", "commerce"),
    (r"\bm\.?\s?a\.?\b(?!\w)", "pg", "arts"),
    (r"\bb\.?\s?a\.?\b(?!\w)", "ug", "arts"),
    (r"\bll\.?\s?b\b|\blaw\b", "ug", "law"),
    (r"\bh\.?\s?s\.?\s?c\b|\b12th\b", "hsc", None),
    (r"\bs\.?\s?s\.?\s?c\b|\b10th\b", "ssc", None),
]
STREAM_WORDS = ["engineering", "medical", "pharmacy", "arts", "commerce", "science", "law"]
YEAR_WORDS = {
    "first": 1,
    "1st": 1,
    "fy": 1,
    "second": 2,
    "2nd": 2,
    "sy": 2,
    "third": 3,
    "3rd": 3,
    "ty": 3,
    "fourth": 4,
    "4th": 4,
    "final": 4,
    "fifth": 5,
    "5th": 5,
}
INSTITUTION_TYPES = ["government", "aided", "unaided", "private"]
DATE_PATTERN = re.compile(r"(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})")


def split_joined_words(text: str) -> str:
    """OCR often drops the space between words: "PriyaSunilPatil" -> "Priya Sunil Patil".
    A capital letter right after a small letter starts a new word (names on
    certificates are Title Case or CAPITALS, so this is safe for them)."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


def clean_text(raw: str) -> str | None:
    text = " ".join(split_joined_words(raw).replace("|", " ").split()).strip(" :.-,")
    return text or None


def parse_date(raw: str) -> str | None:
    """dd/mm/yyyy (Indian order) -> ISO yyyy-mm-dd; None if it is not a real date."""
    match = DATE_PATTERN.search(raw)
    if not match:
        return None
    day, month, year = (int(g) for g in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_money(raw: str) -> int | None:
    """'Rs. 2,40,000/-' -> 240000. Takes the first group of digits and commas."""
    match = re.search(r"\d[\d,]*", raw.replace(" ", ""))
    if not match:
        return None
    digits = match.group().replace(",", "")
    return int(digits) if digits else None


def parse_percent(raw: str) -> float | None:
    match = re.search(r"\d{1,3}(?:\.\d{1,2})?", raw)
    if not match:
        return None
    value = float(match.group())
    return value if 0 <= value <= 100 else None


def parse_gender(raw: str) -> str | None:
    word = raw.strip().lower().split("/")[-1].strip()  # "पुरुष / Male" -> "male"
    return GENDERS.get(word) or next(
        (v for k, v in GENDERS.items() if len(k) > 1 and k in word), None
    )


def parse_category(raw: str) -> str | None:
    """'Scheduled Caste (SC)' -> 'SC'. Short codes must be whole words ('st' in 'Pardhi')."""
    low = raw.lower()
    for word, code in CATEGORY_WORDS:
        if len(word) <= 4:
            if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", low):
                return code
        elif word in low:
            return code
    return None


def parse_course(raw: str) -> tuple[str | None, str | None]:
    low = raw.lower()
    for pattern, level, stream in COURSES:
        if re.search(pattern, low):
            # A stream written in brackets ("B.Sc. (Science)") overrides the default.
            named = next((s for s in STREAM_WORDS if s in low), None)
            return level, named or stream
    return None, next((s for s in STREAM_WORDS if s in low), None)


def parse_year(raw: str) -> int | None:
    low = split_joined_words(raw).lower()
    for word, number in YEAR_WORDS.items():
        if re.search(rf"\b{re.escape(word)}\b", low):
            return number
    match = re.search(r"\b([1-6])\b", low)
    return int(match.group(1)) if match else None


def parse_institution_type(raw: str) -> str | None:
    low = raw.lower()
    if "unaided" in low or "non-aided" in low or "non aided" in low:
        return "unaided"
    return next((t for t in INSTITUTION_TYPES if t in low), None)


def parse_admission_type(raw: str) -> str | None:
    low = raw.lower()
    if "cap" in low.split() or "centralised" in low or "centralized" in low or "cap " in low:
        return "cap"
    if "management" in low:
        return "management"
    if "institute" in low:
        return "institute_level"
    return None


def parse_financial_year(raw: str) -> str | None:
    match = re.search(r"(20\d{2})\s*[-/–]\s*(\d{2,4})", raw)
    if not match:
        return None
    start, end = match.group(1), match.group(2)[-2:]
    return f"{start}-{end}" if int(end) == (int(start) + 1) % 100 else None


def parse_bool(raw: str) -> bool | None:
    low = raw.strip().lower()
    if low.startswith(("yes", "होय", "true")):
        return True
    if low.startswith(("no", "नाही", "false")):
        return False
    return None


def parse_domicile(raw: str) -> str | None:
    low = raw.lower()
    if "maharashtra" in low or "महाराष्ट्र" in raw:
        return "MH"
    return "OTHER" if clean_text(raw) else None


def parse_aadhaar_last4(raw: str) -> str | None:
    """The OCR text is already masked ('XXXX XXXX 4658'); keep only the last 4."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12:
        return last4(digits)
    return digits[-4:] if len(digits) >= 4 else None


# field name -> parser. Fields not listed are plain text (names, district, caste).
PARSERS: dict[str, Any] = {
    "date_of_birth": parse_date,
    "issue_date": parse_date,
    "expiry_date": parse_date,
    "annual_family_income": parse_money,
    "previous_marks_percentage": parse_percent,
    "disability_percentage": parse_percent,
    "gender": parse_gender,
    "category": parse_category,
    "course_year": parse_year,
    "institution_type": parse_institution_type,
    "admission_type": parse_admission_type,
    "financial_year": parse_financial_year,
    "is_hosteller": parse_bool,
    "domicile_state": parse_domicile,
    "aadhaar_last4": parse_aadhaar_last4,
}


def normalise(field: str, raw: str) -> Normalised:
    parser = PARSERS.get(field, clean_text)
    result: Normalised = parser(raw)
    return result
