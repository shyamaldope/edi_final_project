"""Document type classification, keywords first (SPEC F2).

Each document type has STRONG keywords (its title, e.g. "income certificate") and
weak ones (words usually printed on it, e.g. "annual family income"). Score =
3 x strong hits + 1 x weak hits. The best score wins; confidence says how far it
is ahead of the runner-up. No keyword at all -> None, and the LLM is asked
(see extract.py), or the user picks the type.

English and Marathi keywords. Note: the offline OCR (RapidOCR) reads Latin script
only, so Marathi keywords help with PDF text layers; Marathi photos/scans are typed by
Gemini (vision) when it is enabled and the student consented (see extract.py).
"""

from dataclasses import dataclass

KEYWORDS: dict[str, tuple[list[str], list[str]]] = {
    # document type -> (strong keywords, weak keywords)
    "aadhaar": (
        ["aadhaar", "आधार"],
        [
            "unique identification",
            "uidai",
            "enrolment no",
            "government of india",
            "भारत सरकार",
            "mera aadhaar",
        ],
    ),
    "income_certificate": (
        [
            "income certificate",
            "उत्पन्नाचा दाखला",
            "उत्पन्नाचे प्रमाणपत्र",
            "उत्पन्न प्रमाणपत्र",
            "आय प्रमाण पत्र",
            "आय प्रमाणपत्र",
        ],
        ["annual family income", "annual income", "tahsildar", "उत्पन्न", "वार्षिक आय"],
    ),
    "caste_validity_certificate": (
        ["caste validity", "जात वैधता", "validity certificate", "जाति वैधता"],
        ["scrutiny committee", "वैधता"],
    ),
    "caste_certificate": (
        [
            "caste certificate",
            "जातीचे प्रमाणपत्र",
            "जात प्रमाणपत्र",
            "जाति प्रमाण पत्र",
            "जाति प्रमाणपत्र",
        ],
        ["caste:", "category:", "sub-divisional officer", "जात", "जाति"],
    ),
    "domicile_certificate": (
        [
            "domicile certificate",
            "अधिवास प्रमाणपत्र",
            "nationality and domicile",
            "निवास प्रमाण पत्र",
            "निवास प्रमाणपत्र",
            "अधिवास प्रमाण पत्र",
        ],
        ["domicile", "अधिवास", "निवास"],
    ),
    "marksheet": (
        [
            "statement of marks",
            "marksheet",
            "mark sheet",
            "mark statement",
            "grade card",
            "गुणपत्रक",
            "अंकसूची",
            "अंकपत्र",
        ],
        ["seat no", "examination", "result: pass", "grand total", "percentage"],
    ),
    "bonafide_certificate": (
        [
            "bonafide certificate",
            "bona fide",
            "bonafide",
            "study certificate",
            "वास्तविकता प्रमाणपत्र",
            "बोनाफाइड",
        ],
        ["is a bonafide student", "institution type", "academic year"],
    ),
    "admission_letter": (
        ["admission letter", "provisional admission", "प्रवेश पत्र", "प्रवेशाचे पत्र"],
        ["admission type", "allotment", "cap round"],
    ),
    "disability_certificate": (
        [
            "disability certificate",
            "दिव्यांग प्रमाणपत्र",
            "दिव्यांग प्रमाण पत्र",
            "विकलांग प्रमाण पत्र",
            "udid",
        ],
        ["disability percentage", "disability", "दिव्यांग", "अपंग", "विकलांग"],
    ),
    "hostel_certificate": (
        [
            "hostel certificate",
            "वसतिगृह प्रमाणपत्र",
            "छात्रावास प्रमाण पत्र",
            "छात्रावास प्रमाणपत्र",
        ],
        ["hostel", "hostel resident", "वसतिगृह", "छात्रावास"],
    ),
    "gap_certificate": (
        ["gap certificate", "अंतराल प्रमाणपत्र", "खंड प्रमाणपत्र"],
        ["gap period", "gap year"],
    ),
    "school_leaving_certificate": (
        [
            "leaving certificate",
            "transfer certificate",
            "शाळा सोडल्याचा दाखला",
            "स्थानांतरण प्रमाण पत्र",
        ],
        ["school leaving", "general register"],
    ),
    "birth_certificate": (
        ["birth certificate", "जन्म प्रमाणपत्र", "जन्म प्रमाण पत्र"],
        ["place of birth", "जन्म"],
    ),
    # Supporting documents that real schemes ask for (see backend/data/real_schemes).
    # They provide no rule values; they only have to be present (name + issue date).
    "cap_allotment_letter": (
        ["allotment letter", "cap allotment", "allotment order"],
        ["seat allotted", "cap round"],
    ),
    "family_declaration": (
        ["family declaration", "self declaration", "घोषणापत्र", "स्व-घोषणा"],
        ["number of children", "beneficiary children", "declaration"],
    ),
    "attendance_certificate": (
        ["attendance certificate", "उपस्थिती प्रमाणपत्र"],
        ["attendance", "उपस्थिती"],
    ),
    "fee_receipt": (
        ["fee receipt", "शुल्क पावती", "शुल्क रसीद"],
        ["receipt no", "amount paid", "fees paid"],
    ),
    "ration_card": (
        ["ration card", "शिधापत्रिका", "राशन कार्ड"],
        ["family members", "fair price shop"],
    ),
    "father_death_certificate": (
        ["death certificate", "मृत्यू प्रमाणपत्र", "मृत्यु प्रमाण पत्र"],
        ["date of death"],
    ),
    "guardian_certificate": (["guardian certificate", "पालकत्व"], ["guardian"]),
    "affidavit": (["affidavit", "प्रतिज्ञापत्र", "शपथ पत्र"], ["notary", "solemnly affirm"]),
    "pan_card": (["permanent account number", "income tax department"], ["pan card"]),
    "non_creamy_layer_certificate": (
        [
            "non creamy layer",
            "non-creamy layer",
            "नॉन क्रिमीलेअर",
            "नॉन-क्रिमीलेअर",
            "नॉन क्रीमी लेयर",
            "नॉन-क्रीमी लेयर",
        ],
        ["creamy layer", "क्रिमीलेअर", "उन्नत व प्रगत गट", "क्रीमी लेयर"],
    ),
    "ews_certificate": (
        [
            "ews certificate",
            "economically weaker section",
            "income and asset certificate",
            "आर्थिकदृष्ट्या दुर्बल घटक",
            "आर्थिक रूप से कमजोर",
        ],
        ["income and asset", "ews"],
    ),
    "ex_serviceman_certificate": (
        ["ex-serviceman", "ex serviceman", "माजी सैनिक", "भूतपूर्व सैनिक"],
        ["sainik board"],
    ),
    "freedom_fighter_certificate": (
        ["freedom fighter", "स्वातंत्र्य सैनिक", "स्वतंत्रता सेनानी"],
        ["tamrapatra"],
    ),
    "vidyaniketan_entitlement_card": (["vidyaniketan", "विद्यानिकेतन"], ["entitlement card"]),
}


@dataclass
class Classification:
    doc_type: str | None
    confidence: float
    scores: dict[str, int]


def _squash(text: str) -> str:
    """Lower case without spaces: OCR often drops them ("CASTECERTIFICATE")."""
    return "".join(text.lower().split())


def keyword_scores(text: str) -> dict[str, int]:
    low = _squash(text)
    scores: dict[str, int] = {}
    for doc_type, (strong, weak) in KEYWORDS.items():
        hits_strong = sum(1 for k in strong if _squash(k) in low)
        score = 3 * hits_strong + sum(1 for k in weak if _squash(k) in low)
        if score:
            scores[doc_type] = score
    # "caste validity certificate" also contains "caste ... certificate" words:
    # a validity hit means it is the validity certificate, not the caste certificate.
    if "caste_validity_certificate" in scores and scores.get("caste_certificate", 0) <= 3:
        scores.pop("caste_certificate", None)
    # Many certificates print the holder's Aadhaar number ("Aadhaar No.: XXXX XXXX 1234").
    # If another document's TITLE matched and no Aadhaar-card-only words did (UIDAI,
    # enrolment no.), the Aadhaar hit is just that mention, not an Aadhaar card.
    aadhaar_card_words = any(_squash(k) in low for k in KEYWORDS["aadhaar"][1])
    other_title = any(score >= 3 for t, score in scores.items() if t != "aadhaar")
    if "aadhaar" in scores and other_title and not aadhaar_card_words:
        scores.pop("aadhaar")
    return scores


def classify(text: str) -> Classification:
    scores = keyword_scores(text)
    if not scores:
        return Classification(None, 0.0, {})
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best_type, best = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    # 1.0 when nothing else matched; 0.5 when two types tie.
    confidence = round(best / (best + runner_up), 2)
    if best < 3:  # only weak words, no title: less sure
        confidence = round(confidence * 0.7, 2)
    # A bare "Aadhaar" mention without Aadhaar-card-specific words (UIDAI, Govt of India, etc.)
    # often appears on Marathi/Hindi certificates whose title was garbled by Latin-only OCR.
    if best_type == "aadhaar" and not any(
        _squash(k) in _squash(text) for k in KEYWORDS["aadhaar"][1]
    ):
        confidence = min(confidence, 0.6)
    return Classification(best_type, confidence, scores)
