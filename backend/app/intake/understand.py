"""Free-form understanding of what a student says about themselves (journey v2, J2, Step 1).

"I am a girl, third year BTech, SC, my father is a farmer, family income 2 lakh"
  -> gender=female, course_level=ug, course_stream=engineering, degree_name=B.Tech,
     course_year=3, category=SC, annual_family_income=200000   (+ a note: "farmer")

This is the deterministic, offline parser (always available, en / mr / hi). It only
produces CANDIDATE values; nothing is saved until the student confirms the chips
(`/api/intake/confirm`). It never decides eligibility.

Honesty rules:
  * Only registry fields are produced. Things a student says that no rule uses (a parent's
    occupation such as "farmer") are returned as `notes`, shown to the student as
    "noted, not used", never stored as a field.
  * When the text is ambiguous the parser does NOT pick a value: it reports it in
    `unclear` so the conversation asks a question (see plausibility.py). Examples:
    two different current education levels, an income without a unit ("income 2").
  * An age the student states ("I am 13") is not a profile field (age comes from the date
    of birth). It is returned as `stated_age`, used only for plausibility checks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Devanagari digits -> ASCII, so "इयत्ता ७" and "१.५ लाख" are read like "class 7", "1.5 lakh".
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Word boundaries that also work next to Devanagari text and punctuation.
_L = r"(?:^|(?<=[\s,.;:!?।()/\-]))"
_R = r"(?=$|[\s,.;:!?।()/\-])"


def normalise(text: str) -> str:
    """ASCII digits, single spaces, lower case (Devanagari has no case)."""
    return re.sub(r"\s+", " ", text.translate(DEVANAGARI_DIGITS)).strip().lower()


@dataclass
class FreeParse:
    values: dict[str, Any] = field(default_factory=dict)
    stated_age: int | None = None
    # field -> why it is unclear ("several_levels", "no_unit", ...); never guessed.
    unclear: dict[str, str] = field(default_factory=dict)
    # Things understood that no scheme rule uses (shown as "noted, not used").
    notes: list[str] = field(default_factory=list)
    # field -> a short explanation of a conversion shown on the chip ("monthly_x12").
    explain: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------- degrees
# A named degree tells the level, the stream and the degree name at once.
# (pattern, course_level, course_stream or None, degree_name or None)
_DEGREES: list[tuple[str, str, str | None, str | None]] = [
    (r"b\.?\s?tech|बी\.?\s?टेक", "ug", "engineering", "B.Tech"),
    (r"b\.e\.?|bachelor of engineering|बी\.ई\.?", "ug", "engineering", "B.E."),
    (r"mbbs|एमबीबीएस", "ug", "medical", "MBBS"),
    (r"bds", "ug", "dental", "BDS"),
    (r"b\.?\s?pharm(?:acy)?|बी\.?\s?फार्म", "ug", "pharmacy", "B.Pharm"),
    (r"b\.?\s?arch", "ug", "architecture", "B.Arch"),
    (r"b\.?\s?sc\.?\s?(?:nursing)", "ug", "nursing", "B.Sc. Nursing"),
    (r"b\.?\s?sc\.?\s?(?:agri(?:culture)?)", "ug", "agriculture", "B.Sc. Agriculture"),
    (r"b\.?\s?v\.?\s?sc", "ug", "veterinary", "B.V.Sc."),
    (r"b\.?\s?f\.?\s?a", "ug", "fine_arts", "B.F.A."),
    (r"llb|एलएलबी", "ug", "law", "LLB"),
    (r"bba|bms", "ug", "management", None),
    (r"b\.?\s?com|बी\.?\s?कॉम", "ug", "commerce", "B.Com."),
    (r"b\.?\s?sc|बी\.?\s?एससी", "ug", "science", "B.Sc."),
    (r"b\.a\.?|बी\.?\s?ए\.?", "ug", "arts", "B.A."),
    (r"m\.?\s?tech|m\.e\.?|एम\.?\s?टेक", "pg", "engineering", None),
    (r"mba|एमबीए", "pg", "management", None),
    (r"m\.?\s?pharm", "pg", "pharmacy", None),
    (r"m\.?\s?com", "pg", "commerce", None),
    (r"m\.?\s?sc", "pg", "science", None),
    (r"m\.a\.?", "pg", "arts", None),
    (r"diploma|polytechnic|डिप्लोमा|पॉलिटेक्निक", "diploma", None, None),
]
# Bare upper-case abbreviations that are also ordinary words in lower case ("be", "me").
_UPPER_DEGREES = {
    "BE": ("ug", "engineering", "B.E."),
    "BA": ("ug", "arts", "B.A."),
    "ME": ("pg", "engineering", None),
    "MA": ("pg", "arts", None),
}

# Words for an education LEVEL (no stream).
_LEVEL_WORDS: list[tuple[str, str]] = [
    (r"pre[\s-]*matric", "pre_matric"),
    (r"ssc|(?<!pre )(?<!pre-)(?<!post )(?<!post-)matric|दहावी|दसवीं", "ssc"),
    (r"hsc|junior college|ज्युनियर कॉलेज|बारावी|बारहवीं|अकरावी|ग्यारहवीं", "hsc"),
    (r"iti|आयटीआय|आईटीआई", "iti"),
    (r"undergraduate|graduation|पदवी|स्नातक", "ug"),
    (r"engineering|अभियांत्रिकी|इंजीनियरिंग", "ug"),
    (r"postgraduate|post graduation|master'?s|पदव्युत्तर|स्नातकोत्तर", "pg"),
    (r"ph\.?\s?d|doctorate|पीएचडी", "phd"),
]
_STREAM_WORDS: list[tuple[str, str]] = [
    (r"engineering|अभियांत्रिकी|इंजीनियरिंग", "engineering"),
    (r"medical|medicine|वैद्यकीय", "medical"),
    (r"pharmacy|फार्मसी", "pharmacy"),
    (r"nursing|नर्सिंग", "nursing"),
    (r"agriculture|कृषी|कृषि", "agriculture"),
    (r"commerce|वाणिज्य", "commerce"),
    (r"science|विज्ञान", "science"),
    (r"arts|कला", "arts"),
    (r"law|विधी|कानून", "law"),
]

# "passed 10th", "after 12th", "10वी पास": a level already finished, not the current one.
_DONE_BEFORE = (
    r"(?:passed|completed|finished|after|cleared|पास|उत्तीर्ण|नंतर|के बाद)\s*(?:my\s+|the\s+)?"
)
_DONE_AFTER = r"\s*(?:pass(?:ed)?|पास|उत्तीर्ण|झाली|झाले|complete(?:d)?)"

_ORDINAL_YEAR = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "पहिले": 1,
    "पहिल्या": 1,
    "प्रथम": 1,
    "पहला": 1,
    "पहले": 1,
    "दुसरे": 2,
    "दुसऱ्या": 2,
    "द्वितीय": 2,
    "दूसरा": 2,
    "दूसरे": 2,
    "तिसरे": 3,
    "तिसऱ्या": 3,
    "तृतीय": 3,
    "तीसरा": 3,
    "तीसरे": 3,
    "चौथे": 4,
    "चौथ्या": 4,
    "चतुर्थ": 4,
    "चौथा": 4,
}
_YEAR_WORD = r"(?:year|yr|वर्ष|वर्षात|वर्षाला|साल|सालमें|साल में)"
# FY / SY / TY (Maharashtra: first / second / third year of a degree), e.g. "SY BCom".
_FY_SY_TY = {"fy": 1, "sy": 2, "ty": 3}

_CATEGORY: list[tuple[str, str]] = [
    (r"vjnt|vj|nt[\s-]?[a-d]|nt|भटक्या जमाती|विमुक्त जाती", "VJNT"),
    (r"obc|other backward(?: class(?:es)?)?|इ\.?मा\.?व\.?|ओबीसी|इतर मागास", "OBC"),
    (r"sebc|maratha|मराठा", "SEBC"),
    (r"sbc|विशेष मागास", "SBC"),
    (r"ews|economically weaker(?: section)?|आर्थिकदृष्ट्या दुर्बल", "EWS"),
    (r"sc|scheduled caste|अनुसूचित जाती|अनुसूचित जाति|एससी", "SC"),
    (r"st|scheduled tribe|अनुसूचित जमाती|अनुसूचित जनजाति|एसटी", "ST"),
    (r"nb|neo[\s-]?buddhist|नवबौद्ध", "NB"),
    # "open" / "general" are ordinary words: only with "category" or in fixed phrases.
    (
        r"(?:open|general) (?:category|caste|class)|unreserved|खुला प्रवर्ग|खुल्या प्रवर्ग|"
        r"सामान्य वर्ग|सामान्य श्रेणी|जनरल",
        "OPEN",
    ),
]
_GENDER: list[tuple[str, str]] = [
    (r"transgender|तृतीयपंथी|किन्नर", "transgender"),
    (r"female|girl|woman|lady|महिला|मुलगी|स्त्री|लड़की|लडकी|औरत|छात्रा", "female"),
    (r"male|boy|man|पुरुष|मुलगा|लड़का|लडका|आदमी|छात्र", "male"),
]
_MINORITY: list[tuple[str, str]] = [
    (r"muslim|मुस्लिम|मुसलमान", "muslim"),
    (r"christian|ख्रिश्चन|ईसाई", "christian"),
    (r"sikh|शीख|सिख", "sikh"),
    (r"(?<!neo )(?<!neo-)buddhist|(?<!नव)बौद्ध", "buddhist"),
    (r"parsi|पारशी|पारसी", "parsi"),
    (r"jain|जैन", "jain"),
    (r"jewish|ज्यू|यहूदी", "jewish"),
]
# Said, but no scheme rule uses it: shown to the student as "noted, not used".
_NOTES: list[tuple[str, str]] = [
    (r"farmer|farming|शेतकरी|शेती|किसान|खेती", "farmer"),
    (r"labou?rer|daily wage|मजूर|मजदूर", "labourer"),
]


def _has(pattern: str, low: str) -> re.Match[str] | None:
    return re.search(_L + "(?:" + pattern + ")" + _R, low)


def _first(table: list[tuple[str, str]], low: str) -> str | None:
    for pattern, value in table:
        if _has(pattern, low):
            return value
    return None


# --------------------------------------------------------------------- income
_INCOME_WORDS = (
    r"income|earn|earns|earning|salary|उत्पन्न|उत्पन|आय|आमदनी|कमाई|कमाते|पगार|वेतन|"
    r"lakh|lakhs|lac|लाख|per year|a year|yearly|annual|सालाना|वार्षिक"
)
_NUMBER = r"(\d{1,3}(?:,\d{2,3})+|\d{4,9})"
_RUPEE = r"(?:rs\.?|inr|₹|rupees)"
# A plain number counts as income only right after an income word ("income 250000",
# "उत्पन्न 1,20,000") or with a rupee word ("Rs 80000", "80000 रुपये"); never a year in a date.
_PLAIN_AMOUNT = (
    r"(?:income|उत्पन्न|आय|salary|पगार|वेतन|earns?|कमाई|कमाते)\D{0,25}?"
    + _NUMBER
    + _R
    + "|"
    + _RUPEE
    + r"\s*"
    + _NUMBER
    + _R
    + "|"
    + _NUMBER
    + r"\s*(?:rupees|रुपये|रुपए|rs)"
    + _R
)
_MONTHLY = r"per month|a month|monthly|महिना|महिन्याला|महीना|महीने|प्रति माह|मासिक"


def _income(low: str, out: FreeParse) -> None:
    if not re.search(_INCOME_WORDS, low):
        return
    amount: float | None = None
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|l|लाख)" + _R, low):
        amount = float(m.group(1)) * 100_000
    elif m := re.search(r"(\d+(?:\.\d+)?)\s*(?:k|thousand|हजार|हज़ार)" + _R, low):
        amount = float(m.group(1)) * 1_000
    elif m := re.search(_PLAIN_AMOUNT, low):
        amount = float(next(g for g in m.groups() if g).replace(",", ""))
    elif re.search(r"(?:income|उत्पन्न|आय|पगार|salary)\D{0,20}\d", low):
        # "income 2", "उत्पन्न 3": a number with no unit. Lakh or rupees? Ask, never guess.
        out.unclear["annual_family_income"] = "no_unit"
        return
    if amount is None:
        return
    if re.search(_MONTHLY, low):
        amount *= 12
        out.explain["annual_family_income"] = "monthly_x12"
    out.values["annual_family_income"] = int(round(amount))


# --------------------------------------------------------------------- education
def _education(text: str, low: str, out: FreeParse) -> None:
    levels: dict[str, str] = {}  # level -> what was matched (for "several levels")
    stream: str | None = None
    degree: str | None = None

    def done_before(match: re.Match[str]) -> bool:
        before = low[: match.start()]
        after = low[match.end() :]
        return bool(re.search(_DONE_BEFORE + r"$", before) or re.match(_DONE_AFTER + _R, after))

    for pattern, level, strm, name in _DEGREES:
        m = _has(pattern, low)
        if m and not done_before(m):
            levels.setdefault(level, m.group(0))
            stream = stream or strm
            degree = degree or name
    for token, (level, strm, name) in _UPPER_DEGREES.items():
        if re.search(r"(?<![A-Za-z])" + token + r"(?![A-Za-z])", text):
            levels.setdefault(level, token)
            stream = stream or strm
            degree = degree or name

    # School class: "class 7", "7th standard", "std 9", "इयत्ता 7", "कक्षा 7", "7 वी".
    school_class: int | None = None
    class_patterns = [
        r"(?:class|std\.?|standard|इयत्ता|कक्षा)\s*(\d{1,2})(?:st|nd|rd|th)?",
        r"(\d{1,2})(?:st|nd|rd|th)\s*(?:class|std\.?|standard)",
        r"(\d{1,2})\s*(?:वी|वीं|वा)",
        r"(\d{1,2})(?:th)",
    ]
    for pattern in class_patterns:
        for m in re.finditer(_L + pattern + _R, low):
            if done_before(m) or re.match(r"\s*(?:sem|semester|year|yr|वर्ष|साल)", low[m.end() :]):
                continue  # "passed 10th", "4th year", "5th semester": not a school class
            number = int(m.group(1))
            if 1 <= number <= 10:
                school_class = number
                levels.setdefault("pre_matric" if number <= 8 else "ssc", m.group(0))
            elif number in (11, 12):
                levels.setdefault("hsc", m.group(0))
                out.values.setdefault("course_year", number - 10)
            break
        if school_class is not None:
            break

    for pattern, level in _LEVEL_WORDS:
        m = _has(pattern, low)
        if m and not done_before(m):
            # "engineering" also names a stream; it only sets the level if nothing else did.
            if pattern.startswith("engineering") and levels:
                continue
            levels.setdefault(level, m.group(0))

    if stream is None:
        stream = _first(_STREAM_WORDS, low)

    if len(levels) > 1:
        # Two different CURRENT levels ("12th and BSc"): ask which one, never pick.
        out.unclear["course_level"] = "several_levels"
    elif levels:
        level = next(iter(levels))
        out.values["course_level"] = level
        if school_class is not None and level in ("pre_matric", "ssc"):
            out.values["school_class"] = school_class
        if degree and level in ("ug", "diploma"):
            out.values["degree_name"] = degree
    if stream and "course_level" not in out.unclear and levels.keys() - {"pre_matric", "ssc"}:
        out.values["course_stream"] = stream

    # Course year: "third year", "3rd year", "year 3", "तिसरे वर्ष", "SY BCom".
    if "course_year" not in out.values:
        ordinals = "|".join(sorted((re.escape(w) for w in _ORDINAL_YEAR), key=len, reverse=True))
        if m := re.search(_L + "(" + ordinals + r")[\s-]*" + _YEAR_WORD + _R, low):
            out.values["course_year"] = _ORDINAL_YEAR[m.group(1)]
        elif m := re.search(_L + r"(?:year|वर्ष)\s*(\d)" + _R, low):
            out.values["course_year"] = int(m.group(1))
        elif m := re.search(_L + r"(fy|sy|ty)(?=\s?b)", low):
            out.values["course_year"] = _FY_SY_TY[m.group(1)]
            if "course_level" not in out.values and "course_level" not in out.unclear:
                out.values["course_level"] = "ug"
    if "course_level" in out.unclear:
        # The year / class belongs to a level we do not know yet: ask the level first.
        out.values.pop("course_year", None)
        out.values.pop("school_class", None)


# --------------------------------------------------------------------- age, birth
def _age_and_birth(low: str, out: FreeParse) -> None:
    patterns = [
        r"(\d{1,2})\s*(?:years?|yrs?)\s*old",
        r"(?:i am|i'm|im|age|aged|age is|my age is)\s*(\d{1,2})(?:\s*(?:years?|yrs?))?" + _R,
        r"(?:वय|उम्र|उमर)\s*(?:आहे|है)?\s*(\d{1,2})",
        r"(\d{1,2})\s*(?:वर्षांचा|वर्षांची|वर्षाचा|वर्षाची|साल का|साल की|वर्ष का|वर्ष की)",
    ]
    for pattern in patterns:
        if m := re.search(pattern, low):
            out.stated_age = int(m.group(1))
            break
    if re.search(r"born|birth|dob|d\.o\.b|जन्म", low):
        if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", low):
            out.values["date_of_birth"] = m.group(0)
        elif m := re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", low):
            dd, mm, yyyy = int(m.group(1)), int(m.group(2)), int(m.group(3))
            # Kept even if impossible (31/02): the validator then asks again, visibly.
            out.values["date_of_birth"] = f"{yyyy:04d}-{mm:02d}-{dd:02d}"


# --------------------------------------------------------------------- the rest
def _without_degrees(low: str) -> str:
    """The text with degree names blanked out, so "B.Sc." / "B Sc" is never read as the
    category SC."""
    for pattern, *_ in _DEGREES:
        low = re.sub(_L + "(?:" + pattern + ")" + _R, " ", low)
    return re.sub(_L + r"(?:b|m)\.?\s?sc" + _R, " ", low)


_DOMICILE_WORDS = r"domicile|resident|i live|we live|from maharashtra|रहिवासी|राहतो|राहते|निवासी|मूळ"


def _family_and_other(low: str, out: FreeParse) -> None:
    words = _without_degrees(low)
    if gender := _first(_GENDER, words):
        out.values["gender"] = gender
    if category := _first(_CATEGORY, words):
        out.values["category"] = category
    if minority := _first(_MINORITY, words):
        out.values["minority_community"] = minority

    # Disability: a percentage next to the word is the disability %, not marks.
    disability_pct = re.search(
        r"(\d{1,3})\s*(?:%|percent|टक्के|प्रतिशत)\s*(?:disab|handicap|दिव्यांग|अपंग|विकलांग)", low
    )
    if disability_pct:
        out.values["has_disability"] = True
        out.values["disability_percentage"] = int(disability_pct.group(1))
    elif re.search(r"(?:no|not|without|नाही|नहीं)\s*(?:any\s*)?(?:disab|handicap)", low):
        out.values["has_disability"] = False
    elif re.search(r"disab|handicap|दिव्यांग|अपंग|विकलांग", low):
        out.values["has_disability"] = True

    if not disability_pct:
        pct = re.search(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent|percentage|टक्के|प्रतिशत)", low)
        if pct:
            out.values["previous_marks_percentage"] = float(pct.group(1))

    if re.search(_DOMICILE_WORDS, low):
        if re.search(r"maharashtra|महाराष्ट्र", low):
            out.values["domicile_state"] = "MH"
        elif re.search(r"outside maharashtra|other state|दुसऱ्या राज्य|अन्य राज्य", low):
            out.values["domicile_state"] = "OTHER"

    if re.search(r"ex[\s-]?serviceman|retired (?:army|soldier)|माजी सैनिक|पूर्व सैनिक", low):
        out.values["parent_ex_serviceman"] = True
    if re.search(r"freedom fighter|स्वातंत्र्य सैनिक|स्वतंत्रता सेनानी", low):
        out.values["parent_freedom_fighter"] = True

    if re.search(r"day scholar|not in (?:a |the )?hostel|घरून|घर से", low):
        out.values["is_hosteller"] = False
    elif re.search(r"hostel|वसतिगृह|होस्टेल|छात्रावास", low):
        out.values["is_hosteller"] = True

    if re.search(_L + r"(?:unmarried|single|अविवाहित)" + _R, low):
        out.values["marital_status"] = "unmarried"
    elif re.search(_L + r"(?:married|विवाहित|शादीशुदा)" + _R, low):
        out.values["marital_status"] = "married"

    if re.search(r"(?<![a-z])(?:cap|centrali[sz]ed admission|cet)(?![a-z])", low):
        out.values["admission_type"] = "cap"
    elif re.search(r"management quota", low):
        out.values["admission_type"] = "management"

    for pattern, note in _NOTES:
        if _has(pattern, low) and note not in out.notes:
            out.notes.append(note)


def parse_free_text(text: str) -> FreeParse:
    """Understand a whole sentence into candidate values (see the module docstring)."""
    low = normalise(text)
    out = FreeParse()
    _education(text.translate(DEVANAGARI_DIGITS), low, out)
    _income(low, out)
    _age_and_birth(low, out)
    _family_and_other(low, out)
    return out
