"""Document type classification, keywords first (SPEC F2).

Each document type has STRONG keywords (its title, e.g. "income certificate") and
weak ones (words usually printed on it, e.g. "annual family income"). Score =
3 x strong hits + 1 x weak hits. The best score wins; confidence says how far it
is ahead of the runner-up. No keyword at all -> None, and the LLM is asked
(see extract.py), or the user picks the type.

English and Marathi keywords. Note: the offline OCR (RapidOCR) reads Latin script
only, so Marathi keywords help only with PDF text layers for now.
"""

from dataclasses import dataclass

KEYWORDS: dict[str, tuple[list[str], list[str]]] = {
    # document type -> (strong keywords, weak keywords)
    "aadhaar": (["aadhaar", "आधार"], ["unique identification", "uidai", "enrolment no"]),
    "income_certificate": (
        ["income certificate", "उत्पन्नाचा दाखला", "उत्पन्न प्रमाणपत्र"],
        ["annual family income", "annual income", "tahsildar", "उत्पन्न"],
    ),
    "caste_validity_certificate": (
        ["caste validity", "जात वैधता", "validity certificate"],
        ["scrutiny committee", "वैधता"],
    ),
    "caste_certificate": (
        ["caste certificate", "जातीचे प्रमाणपत्र", "जात प्रमाणपत्र"],
        ["caste:", "category:", "sub-divisional officer", "जात"],
    ),
    "domicile_certificate": (
        ["domicile certificate", "अधिवास प्रमाणपत्र", "nationality and domicile"],
        ["domicile", "अधिवास"],
    ),
    "marksheet": (
        ["statement of marks", "marksheet", "mark sheet", "गुणपत्रक"],
        ["seat no", "examination", "result: pass", "grand total"],
    ),
    "bonafide_certificate": (
        ["bonafide certificate", "bona fide", "bonafide", "वास्तविकता प्रमाणपत्र"],
        ["is a bonafide student", "institution type", "academic year"],
    ),
    "admission_letter": (
        ["admission letter", "provisional admission", "प्रवेश पत्र"],
        ["admission type", "allotment", "cap round"],
    ),
    "disability_certificate": (
        ["disability certificate", "दिव्यांग प्रमाणपत्र", "udid"],
        ["disability percentage", "disability", "दिव्यांग", "अपंग"],
    ),
    "hostel_certificate": (["hostel certificate", "वसतिगृह प्रमाणपत्र"], ["hostel", "वसतिगृह"]),
    "gap_certificate": (["gap certificate"], ["gap period", "gap year"]),
    "school_leaving_certificate": (
        ["leaving certificate", "शाळा सोडल्याचा दाखला"],
        ["school leaving", "general register"],
    ),
    "birth_certificate": (["birth certificate", "जन्म प्रमाणपत्र"], ["place of birth", "जन्म"]),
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
    return Classification(best_type, confidence, scores)
