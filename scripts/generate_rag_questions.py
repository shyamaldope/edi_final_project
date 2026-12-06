"""Generate backend/eval/rag_questions.jsonl (SPEC §13: RAG questions, en/mr).

For each synthetic GR we ask about its income limit, documents, benefit and who is
eligible, in English and in Marathi; the answer is the passage (GR + page) that holds
the sentence; `marker` is a phrase that passage must contain (found in
data/synthetic_grs/*.json). Plus hand-written topic questions
("scholarship for girls in engineering") that do not name the scheme.

Marathi questions come in two styles: code-mixed (Marathi with the English scheme
words, as students often write) and pure Marathi. The GR text is English, so pure
Marathi questions test whether retrieval can cross languages; with the offline mock
embedder it mostly cannot (reported honestly in EVALUATION.md).

Run: python scripts/generate_rag_questions.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GR_DIR = ROOT / "backend" / "data" / "synthetic_grs"
SCHEME_DIR = ROOT / "backend" / "data" / "synthetic_schemes"
OUT = ROOT / "backend" / "eval" / "rag_questions.jsonl"

# question type -> (sentence marker in the GR, English template, Marathi templates)
TYPES = {
    "income": (
        "income must",
        "What is the family income limit for the {short}?",
        "{short} साठी income limit किती आहे?",
        "{mr} साठी कुटुंबाच्या उत्पन्नाची मर्यादा किती आहे?",
    ),
    "documents": (
        "documents required",
        "Which documents do I have to upload for the {short}?",
        "{short} साठी कोणते documents upload करावे लागतात?",
        "{mr} साठी कोणती कागदपत्रे लागतात?",
    ),
    "benefit": (
        "the benefit is",
        "How much money does the {short} give per year?",
        "{short} मध्ये दरवर्षी किती benefit मिळतो?",
        "{mr} मध्ये दरवर्षी किती रक्कम मिळते?",
    ),
    "eligibility": (
        "eligibility conditions",
        "Who can apply for the {short}? What are the eligibility conditions?",
        "{short} साठी eligibility conditions काय आहेत?",
        "{mr} साठी कोण अर्ज करू शकतो?",
    ),
}

# Hand-written topic questions that do not name the scheme: (lang, question, scheme, marker)
TOPICS = [
    (
        "en",
        "Is there a scholarship for girls studying engineering?",
        "syn_women_engineering_merit",
        "eligibility conditions",
    ),
    (
        "en",
        "Support for students with a disability of 40 percent",
        "syn_disability_support",
        "eligibility conditions",
    ),
    (
        "en",
        "What is the age limit for the PhD research fellowship?",
        "syn_research_fellowship",
        "eligibility conditions",
    ),
    (
        "en",
        "Allowance for students who live in a hostel",
        "syn_hostel_allowance",
        "eligibility conditions",
    ),
    (
        "en",
        "Merit award for first year students with high marks",
        "syn_first_year_merit",
        "eligibility conditions",
    ),
    (
        "en",
        "Fee support for economically weaker section students",
        "syn_ews_fee_support",
        "eligibility conditions",
    ),
    (
        "en",
        "Post-matric scholarship for SC and ST students: income limit",
        "syn_sc_st_postmatric",
        "income must",
    ),
    (
        "en",
        "Is a caste validity certificate needed for the OBC tuition fee scheme?",
        "syn_obc_tuition_support",
        "documents required",
    ),
    (
        "mr",
        "engineering शिकणाऱ्या मुलींसाठी scholarship आहे का?",
        "syn_women_engineering_merit",
        "eligibility conditions",
    ),
    (
        "mr",
        "hostel मध्ये राहणाऱ्या विद्यार्थ्यांसाठी allowance",
        "syn_hostel_allowance",
        "eligibility conditions",
    ),
]


def short_name(name: str) -> str:
    return name.removeprefix("Demo ").replace(" (SYNTHETIC)", "")


def page_of(gr: dict, marker: str) -> int | None:
    for number, lines in enumerate(gr["pages"], start=1):
        if any(marker in line.lower() for line in lines):
            return number
    return None


def main() -> int:
    rows = []
    for path in sorted(GR_DIR.glob("gr_*.json")):
        gr = json.loads(path.read_text("utf-8"))
        scheme = json.loads((SCHEME_DIR / f"{gr['scheme_id']}.json").read_text("utf-8"))
        short = short_name(scheme["name"]["en"])
        mr = scheme["name"].get("mr") or short
        for kind, (marker, en, mixed, pure) in TYPES.items():
            page = page_of(gr, marker)
            if page is None:
                continue  # e.g. no income rule / no verified amount in this GR
            target = {"doc_id": gr["doc_id"], "pages": [page], "marker": marker, "type": kind}
            rows.append({"lang": "en", "style": "en", "question": en.format(short=short), **target})
            rows.append(
                {
                    "lang": "mr",
                    "style": "code_mixed",
                    "question": mixed.format(short=short),
                    **target,
                }
            )
            rows.append({"lang": "mr", "style": "pure", "question": pure.format(mr=mr), **target})
    for lang, question, scheme_id, marker in TOPICS:
        gr = json.loads((GR_DIR / f"gr_{scheme_id}.json").read_text("utf-8"))
        rows.append({
            "lang": lang, "style": "topic", "question": question, "doc_id": gr["doc_id"],
            "pages": [page_of(gr, marker)], "marker": marker, "type": "topic",
        })  # fmt: skip
    with OUT.open("w", encoding="utf-8") as f:
        for i, row in enumerate(rows):
            f.write(json.dumps({"id": f"q{i:03d}", **row}, ensure_ascii=False) + "\n")
    print(f"Wrote {len(rows)} questions to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
