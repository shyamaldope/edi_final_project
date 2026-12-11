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
    # Marathi / Hindi words as printed on Maharashtra documents.
    "स्त्री": "female",
    "महिला": "female",
    "मुलगी": "female",
    "बालिका": "female",
    "लड़की": "female",
    "पुरुष": "male",
    "पुरूष": "male",
    "मुलगा": "male",
    "लड़का": "male",
    "तृतीयपंथी": "transgender",
    "female": "female",
    "f": "female",
    "male": "male",
    "m": "male",
    "transgender": "transgender",
    "t": "transgender",
}

# Longest phrases first: "other backward class" must win over "other".
CATEGORY_WORDS = [
    # Marathi / Hindi names first (certificates in Maharashtra are often only in Marathi).
    ("अनुसूचित जमाती", "ST"),
    ("अनुसूचित जनजाति", "ST"),
    ("अनुसूचित जाती", "SC"),
    ("अनुसूचित जाति", "SC"),
    ("नवबौद्ध", "NB"),
    ("विमुक्त जाती", "VJNT"),
    ("भटक्या जमाती", "VJNT"),
    ("विशेष मागास", "SBC"),
    ("सामाजिक आणि शैक्षणिक", "SEBC"),
    ("सामाजिक व शैक्षणिक", "SEBC"),
    ("आर्थिकदृष्ट्या दुर्बल", "EWS"),
    ("आर्थिक दृष्ट्या दुर्बल", "EWS"),
    ("आर्थिक रूप से कमजोर", "EWS"),
    ("इतर मागास", "OBC"),
    ("अन्य पिछड़ा", "OBC"),
    ("खुला", "OPEN"),
    ("अराखीव", "OPEN"),
    ("अनारक्षित", "OPEN"),
    ("सामान्य", "OPEN"),
    ("इ.मा.व.", "OBC"),
    ("इमाव", "OBC"),
    ("अ.जा.", "SC"),
    ("अ.ज.", "ST"),
    ("वि.जा.भ.ज.", "VJNT"),
    ("वि.जा.", "VJNT"),
    ("भ.ज.", "VJNT"),
    ("वि.मा.प्र.", "SBC"),
    ("आ.दु.घ.", "EWS"),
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
    ("dt/vj", "VJNT"),
    ("nt-", "VJNT"),
    ("nt(", "VJNT"),
    ("nt ", "VJNT"),
    ("dt(", "VJNT"),
    ("vj(", "VJNT"),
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
    (r"\bph\.?\s?d\b|पीएच\.?\s?डी", "phd", None),
    (
        r"\bdiploma\b|\bpolytechnic\b|\bi\.?\s?t\.?\s?i\.?\b|पदविका|डिप्लोमा",
        "diploma",
        "engineering",
    ),
    (
        r"\bm\.?\s?tech\b|\bm\.?\s?e\.?\b|\bmaster\s+of\s+(?:technology|engineering)\b|"
        r"एम\.?\s?टेक|एम\.?\s?ई",
        "pg",
        "engineering",
    ),
    (
        r"\bb\.?\s?tech\b|\bb\.?\s?e\.?\b(?!\w)|\bb\.?\s?arch\b|\bengineering\b|"
        r"\bbachelor\s+of\s+(?:technology|engineering)\b|बी\.?\s?टेक|बी\.?\s?ई|अभियांत्रिकी",
        "ug",
        "engineering",
    ),
    (
        r"\bm\.?\s?b\.?\s?b\.?\s?s\b|\bb\.?\s?d\.?\s?s\b|\bb\.?\s?a\.?\s?m\.?\s?s\b|\bb\.?\s?h\.?\s?m\.?\s?s\b|\bmedical\b|वैद्यकीय",
        "ug",
        "medical",
    ),
    (r"\bm\.?\s?pharm|एम\.?\s?फार्म", "pg", "pharmacy"),
    (r"\bb\.?\s?pharm|\bpharmacy\b|बी\.?\s?फार्म|औषधनिर्माण", "ug", "pharmacy"),
    (r"\bm\.?\s?sc\b|\bm\.?\s?c\.?\s?a\b|एम\.?\s?एस्सी", "pg", "science"),
    (r"\bb\.?\s?sc\b|\bb\.?\s?c\.?\s?a\b|बी\.?\s?एस्सी", "ug", "science"),
    (r"\bm\.?\s?com\b|\bm\.?\s?b\.?\s?a\b|एम\.?\s?कॉम", "pg", "commerce"),
    (r"\bb\.?\s?com\b|\bb\.?\s?b\.?\s?a\b|बी\.?\s?कॉम", "ug", "commerce"),
    (r"\bm\.?\s?a\.?\b(?!\w)|एम\.?\s?ए", "pg", "arts"),
    (r"\bb\.?\s?a\.?\b(?!\w)|बी\.?\s?ए", "ug", "arts"),
    (r"\bll\.?\s?m\b", "pg", "law"),
    (r"\bll\.?\s?b\b|\blaw\b|विधी", "ug", "law"),
    (r"\bh\.?\s?s\.?\s?c\b|\b12th\b|12\s*वी|इयत्ता\s*12|कक्षा\s*12", "hsc", None),
    (r"\bs\.?\s?s\.?\s?c\b|\b10th\b|10\s*वी|इयत्ता\s*10|कक्षा\s*10", "ssc", None),
]
STREAM_WORDS = ["engineering", "medical", "pharmacy", "arts", "commerce", "science", "law"]
_MARATHI_STREAMS = {
    "अभियांत्रिकी": "engineering",
    "वैद्यकीय": "medical",
    "औषधनिर्माण": "pharmacy",
    "कला": "arts",
    "वाणिज्य": "commerce",
    "विज्ञान": "science",
    "विधी": "law",
}
YEAR_WORDS = {
    "first": 1,
    "1st": 1,
    "fy": 1,
    "प्रथम": 1,
    "पहिला": 1,
    "पहला": 1,
    "second": 2,
    "2nd": 2,
    "sy": 2,
    "द्वितीय": 2,
    "दुसरा": 2,
    "दूसरा": 2,
    "third": 3,
    "3rd": 3,
    "ty": 3,
    "तृतीय": 3,
    "तिसरा": 3,
    "तीसरा": 3,
    "fourth": 4,
    "4th": 4,
    "final": 4,
    "चतुर्थ": 4,
    "चौथा": 4,
    "fifth": 5,
    "5th": 5,
    "पाचवा": 5,
    "पाँचवा": 5,
}
_ROMAN_YEARS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}
INSTITUTION_TYPES = ["government", "aided", "unaided", "private"]
DATE_PATTERN = re.compile(r"(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})")
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_MONTHS = {
    "jan": 1,
    "january": 1,
    "जानेवारी": 1,
    "जनवरी": 1,
    "feb": 2,
    "february": 2,
    "फेब्रुवारी": 2,
    "फरवरी": 2,
    "mar": 3,
    "march": 3,
    "मार्च": 3,
    "apr": 4,
    "april": 4,
    "एप्रिल": 4,
    "अप्रैल": 4,
    "may": 5,
    "मे": 5,
    "मई": 5,
    "jun": 6,
    "june": 6,
    "जून": 6,
    "jul": 7,
    "july": 7,
    "जुलै": 7,
    "जुलाई": 7,
    "aug": 8,
    "august": 8,
    "ऑगस्ट": 8,
    "अगस्त": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "सप्टेंबर": 9,
    "सितंबर": 9,
    "oct": 10,
    "october": 10,
    "ऑक्टोबर": 10,
    "अक्टूबर": 10,
    "nov": 11,
    "november": 11,
    "नोव्हेंबर": 11,
    "नवंबर": 11,
    "dec": 12,
    "december": 12,
    "डिसेंबर": 12,
    "दिसंबर": 12,
}
_DMY_MONTH = re.compile(r"(\d{1,2})\s*[-/\s]\s*([A-Za-z\u0900-\u097f]+)\s*[-/,\s]\s*(\d{4})", re.U)
_MDY_MONTH = re.compile(r"([A-Za-z\u0900-\u097f]+)\s+(\d{1,2})\s*,\s*(\d{4})", re.U)


def split_joined_words(text: str) -> str:
    """OCR often drops the space between words: "PriyaSunilPatil" -> "Priya Sunil Patil".
    A capital letter right after a small letter starts a new word (names on
    certificates are Title Case or CAPITALS, so this is safe for them)."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


def clean_text(raw: str) -> str | None:
    text = " ".join(split_joined_words(raw).replace("|", " ").split()).strip(" :.-,")
    return text or None


def parse_date(raw: str) -> str | None:
    """dd/mm/yyyy (Indian order), yyyy-mm-dd, or dd Month yyyy -> ISO yyyy-mm-dd."""
    match = DATE_PATTERN.search(raw)
    if match:
        day, month, year = (int(g) for g in match.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    iso = _ISO_DATE.search(raw)
    if iso:
        year, month, day = (int(g) for g in iso.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    dmy = _DMY_MONTH.search(raw)
    if dmy:
        month_num = _MONTHS.get(dmy.group(2).lower())
        if month_num:
            try:
                return date(int(dmy.group(3)), month_num, int(dmy.group(1))).isoformat()
            except ValueError:
                return None
    mdy = _MDY_MONTH.search(raw)
    if mdy:
        month_num = _MONTHS.get(mdy.group(1).lower())
        if month_num:
            try:
                return date(int(mdy.group(3)), month_num, int(mdy.group(2))).isoformat()
            except ValueError:
                return None
    return None


_FIN_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*[-/–]\s*\d{2,4}(?!\d)")
_CURRENCY = r"(?:rs\.?|₹|inr|रु\.?|रुपये|रू\.?)"
_LAKH = r"(lakhs?|lacs?|लाख)"


def ascii_digits(text: str) -> str:
    """Devanagari digits (०-९) -> 0-9, so every parser sees one digit system."""
    return text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))


def parse_money(raw: str) -> int | None:
    """'Rs. 2,40,000/-' -> 240000; 'रुपये १.५ लाख' -> 150000.

    Real income certificates print the amount next to a financial year or a date
    ("2025-26 : रु. 2,40,000"), so those are removed first; the number after a
    currency sign wins over any other number. 'lakh' / 'लाख' after a number multiplies
    it by 1,00,000 (amounts written only in words are not read).
    """
    text = DATE_PATTERN.sub(" ", _FIN_YEAR.sub(" ", ascii_digits(raw)))
    match = re.search(rf"{_CURRENCY}\s*(\d[\d,]*(?:\.\d+)*)\s*{_LAKH}?", text, re.I)
    if not match:
        match = re.search(rf"(\d[\d,]*(?:\.\d+)*)\s*{_LAKH}?", text, re.I)
    if not match:
        return None
    number_text = match.group(1).replace(",", "").rstrip(".")
    if number_text.count(".") > 1:  # '3.25.000' = 3,25,000 (dots used as group marks)
        number_text = number_text.replace(".", "")
    if not number_text:
        return None
    number = float(number_text)
    if match.group(2):
        number *= 100_000
    return int(round(number))


def parse_percent(raw: str) -> float | None:
    pct = re.search(r"(?<!\d)(\d{1,3}(?:\.\d{1,2})?)\s*%", raw)
    if pct:
        value = float(pct.group(1))
        return value if 0 <= value <= 100 else None
    prefixed = re.search(r"%\s*[a-zA-Z]*\s*(\d{1,3}(?:\.\d{1,2})?)(?!\d)", raw)
    if prefixed:
        value = float(prefixed.group(1))
        return value if 0 <= value <= 100 else None
    for match in re.finditer(r"(?<!\d)(\d{1,3}(?:\.\d{1,2})?)(?!\d)", raw):
        value = float(match.group(1))
        if 0 <= value <= 100:
            return value
    return None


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
            tail = r"(?![a-z])" if word[-1].isalpha() else ""
            if re.search(rf"(?<![a-z]){re.escape(word)}{tail}", low):
                return code
        elif word in low:
            return code
    return None


def parse_course(raw: str) -> tuple[str | None, str | None]:
    norm = ascii_digits(raw)
    low = norm.lower()
    named = next((s for s in STREAM_WORDS if s in low), None) or next(
        (v for k, v in _MARATHI_STREAMS.items() if k in norm), None
    )
    for pattern, level, stream in COURSES:
        if re.search(pattern, low):
            # A stream written in brackets ("B.Sc. (Science)") overrides the default.
            return level, named or stream
    return None, named


def parse_year(raw: str) -> int | None:
    low = split_joined_words(ascii_digits(raw)).lower()
    for word, number in YEAR_WORDS.items():
        if word.isascii():
            if re.search(rf"\b{re.escape(word)}\b", low):
                return number
        elif word in low:
            return number
    for roman, number in _ROMAN_YEARS.items():
        if re.search(rf"\b{roman}\b", low):
            return number
    match = re.search(r"\b([1-6])\b", low)
    return int(match.group(1)) if match else None


def parse_institution_type(raw: str) -> str | None:
    low = raw.lower()
    if (
        "unaided" in low
        or "non-aided" in low
        or "non aided" in low
        or "विनाअनुदानित" in raw
        or "गैर-अनुदानित" in raw
    ):
        return "unaided"
    if (
        "aided" in low or "अनुदानित" in raw
    ):  # "Government Aided" / "Govt. Aided" is aided, not government
        return "aided"
    if "शासकीय" in raw or "सरकारी" in raw:
        return "government"
    if "खाजगी" in raw or "निजी" in raw:
        return "private"
    return next((t for t in INSTITUTION_TYPES if t in low), None)


def parse_admission_type(raw: str) -> str | None:
    low = raw.lower()
    if (
        "cap" in low.split()
        or "centralised" in low
        or "centralized" in low
        or "cap " in low
        or "केंद्रीभूत" in raw
        or "केंद्रीय" in raw
    ):
        return "cap"
    if "management" in low or "व्यवस्थापन" in raw:
        return "management"
    if "institute" in low or "संस्थास्तरीय" in raw:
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
    if low.startswith(("yes", "होय", "true", "हाँ", "हां")):
        return True
    if low.startswith(("no", "नाही", "false", "नहीं")):
        return False
    if any(
        w in low
        for w in (
            "hostel resident",
            "staying in hostel",
            "residing in",
            "वसतिगृह",
            "छात्रावास",
            "निवासी",
        )
    ) and not any(neg in low for neg in ("not ", "नाही", "नहीं")):
        return True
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


def parse_qualification_level(raw: str) -> str | None:
    low = re.sub(r"\s+", " ", raw.strip().lower())
    joined = low.replace(" ", "")  # OCR often joins the words of an all-caps title
    # Real marksheets name the exam, not a level: "HIGHER SECONDARY CERTIFICATE
    # EXAMINATION", "Std XII", "उच्च माध्यमिक". Checked before the 10th words because
    # "higher secondary" contains "secondary".
    if "highersecondary" in joined or "उच्चमाध्यमिक" in joined:
        return "hsc"
    if re.search(r"\b(?:std|class|standard)\.? ?(?:xii|12)\b", low):
        return "hsc"
    ssc_words = ("10th", "ssc", "s.s.c", "matric", "दहावी", "secondaryschool", "माध्यमिकशालांत")
    if any(k in joined for k in ssc_words) or re.search(
        r"\b(?:std|class|standard)\.? ?(?:x|10)\b", low
    ):
        return "ssc"
    if any(k in joined for k in ("12th", "hsc", "h.s.c", "बारावी")):
        return "hsc"
    diploma_words = ("diploma", "polytechnic", "msbte", "technicaleducation", "पदविका")
    if any(k in joined for k in diploma_words):
        return "diploma"
    if any(
        k in low for k in ("post graduat", "m.e", "m.tech", "m.sc", "m.a", "m.com")
    ) or re.search(r"\bpg\b", low):
        return "pg"
    if any(
        k in low for k in ("graduat", "b.e", "b.tech", "b.sc", "b.a", "b.com", "degree")
    ) or re.search(r"\bug\b", low):
        return "ug"
    return None


def parse_school_board(raw: str) -> str | None:
    joined = raw.strip().lower().replace(" ", "")  # OCR often joins all-caps title words
    if "technicaleducation" in joined or "msbte" in joined:
        return "other"  # the diploma board (MSBTE): kept as printed for diploma_board
    if any(k in joined for k in ("msbshse", "maharashtrastateboard", "puneboard", "stateboard")):
        return "maharashtra_state_board"
    if "cbse" in joined or "centralboardofsecondary" in joined:
        return "cbse"
    if "icse" in joined or "indianschoolcertificate" in joined:
        return "icse"
    return "other" if clean_text(raw) else None


def parse_result_status(raw: str) -> str | None:
    """PASS / FAIL / ATKT whatever the OCR did to the case and spaces ("PAs S" -> PASS);
    anything else (e.g. "First Class") is kept as printed."""
    letters = re.sub(r"[^a-z]", "", raw.lower())
    if letters.startswith("pass") or letters.startswith("uttirn"):
        return "PASS"
    if letters.startswith("fail") or letters.startswith("anuttirn"):
        return "FAIL"
    if "atkt" in letters:
        return "ATKT"
    if "उत्तीर्ण" in raw and "अनुत्तीर्ण" not in raw:
        return "PASS"
    if "अनुत्तीर्ण" in raw:
        return "FAIL"
    return clean_text(raw) or None


def parse_passing_year(raw: str) -> int | None:
    m = re.search(r"\b(19\d{2}|20\d{2})\b", raw)
    return int(m.group(1)) if m else None


def parse_positive_int(raw: str) -> int | None:
    m = re.search(r"\b(\d{1,5})\b", raw)
    return int(m.group(1)) if m else None


def parse_gpa(raw: str) -> float | None:
    m = re.search(r"\b(\d{1,2}(?:\.\d{1,2})?)\b", raw)
    if not m:
        return None
    val = float(m.group(1))
    return val if 0.0 <= val <= 10.0 else None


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
    "current_semester": parse_positive_int,
    "last_exam_passing_year": parse_passing_year,
    "latest_sgpa": parse_gpa,
    "latest_cgpa": parse_gpa,
    "marks_obtained": parse_positive_int,
    "total_marks": parse_positive_int,
    "result_status": parse_result_status,
    "qualification_level": parse_qualification_level,
    "school_board": parse_school_board,
    "institution_type": parse_institution_type,
    "admission_type": parse_admission_type,
    "financial_year": parse_financial_year,
    "is_hosteller": parse_bool,
    "domicile_state": parse_domicile,
    "aadhaar_last4": parse_aadhaar_last4,
}


def normalise(field: str, raw: str) -> Normalised:
    """Typed fields are parsed on ASCII digits ('२०२५-२६' -> '2025-26'); plain text
    fields (names, district, caste) are kept exactly as printed, in their own script."""
    parser = PARSERS.get(field)
    if parser is None:
        return clean_text(raw)
    result: Normalised = parser(ascii_digits(raw))
    return result
