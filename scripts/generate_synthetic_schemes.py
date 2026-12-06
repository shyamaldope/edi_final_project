"""Generate SYNTHETIC demo schemes and their synthetic GR texts.

    python scripts/generate_synthetic_schemes.py            # 8 demo schemes
    python scripts/generate_synthetic_schemes.py --scale 1000 --out <dir>   # scale test

Everything here is made up for testing and demos. Names end with "(SYNTHETIC)", the
DSL has "synthetic": true and the UI labels them. None of these numbers are official
values (CLAUDE.md rule 2). Real schemes go in backend/data/gold_schemes/ and are
entered by hand from the official GR.

Each scheme gets a GR text (backend/data/synthetic_grs/<id>.json): pages of plain
sentences. Every rule's source.quote is copied from a sentence in that text, so the
Phase 2 ingestion pipeline can be scored against these schemes (extraction F1).
"""

import argparse
import json
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCHEMES_OUT = ROOT / "backend" / "data" / "synthetic_schemes"
GRS_OUT = ROOT / "backend" / "data" / "synthetic_grs"


def cond(rid: str, field: str, op: str, value: Any, gr_id: str, quote: str) -> dict[str, Any]:
    return {
        "id": rid,
        "field": field,
        "op": op,
        "value": value,
        "source": {"doc_id": gr_id, "page": 2, "quote": quote},
    }


# Each entry: scheme fields + "rules" as (id, field, op, value, sentence) + documents.
SCHEMES: list[dict[str, Any]] = [
    {
        "scheme_id": "syn_women_engineering_merit",
        "name": {
            "en": "Demo Merit Scholarship for Women in Engineering (SYNTHETIC)",
            "mr": "अभियांत्रिकी विद्यार्थिनींसाठी गुणवत्ता शिष्यवृत्ती (डेमो, कृत्रिम)",
            "hi": "इंजीनियरिंग छात्राओं के लिए मेरिट छात्रवृत्ति (डेमो, कृत्रिम)",
        },
        "benefit": ("Fixed yearly scholarship.", 25000, True),
        "rules": [
            ("r1", "gender", "==", "female", "The applicant must be a female student."),
            (
                "r2",
                "course_stream",
                "==",
                "engineering",
                "The applicant must be enrolled in an engineering course.",
            ),
            (
                "r3",
                "previous_marks_percentage",
                ">=",
                60,
                "The applicant must have scored at least 60 percent marks in the "
                "previous examination.",
            ),
            (
                "r4",
                "annual_family_income",
                "<=",
                800000,
                "The annual family income must not exceed Rs. 8,00,000.",
            ),
            ("r5", "domicile_state", "==", "MH", "The applicant must be domiciled in Maharashtra."),
        ],
        "documents": [
            ("aadhaar", None),
            ("income_certificate", "current_or_previous"),
            ("marksheet", None),
            ("domicile_certificate", None),
            ("bonafide_certificate", None),
        ],
    },
    {
        "scheme_id": "syn_sc_st_postmatric",
        "name": {
            "en": "Demo Post-Matric Support for SC/ST Students (SYNTHETIC)",
            "mr": "अनुसूचित जाती/जमाती विद्यार्थ्यांसाठी मॅट्रिकोत्तर सहाय्य (डेमो, कृत्रिम)",
            "hi": "अनुसूचित जाति/जनजाति छात्रों के लिए मैट्रिकोत्तर सहायता (डेमो, कृत्रिम)",
        },
        "benefit": ("Tuition fees and a maintenance allowance.", None, False),
        "rules": [
            (
                "r1",
                "category",
                "in",
                ["SC", "ST"],
                "The scheme is open to students belonging to the Scheduled Castes or "
                "Scheduled Tribes.",
            ),
            (
                "r2",
                "annual_family_income",
                "<=",
                250000,
                "The annual income of the parents or guardians must not exceed Rs. 2,50,000.",
            ),
            (
                "r3",
                "course_level",
                "in",
                ["hsc", "diploma", "ug", "pg", "phd"],
                "The student must be studying in a post-matriculation course.",
            ),
            ("r4", "domicile_state", "==", "MH", "The student must be domiciled in Maharashtra."),
        ],
        "documents": [
            ("caste_certificate", None),
            ("caste_validity_certificate", None),
            ("income_certificate", "current_or_previous"),
            ("domicile_certificate", None),
            ("bonafide_certificate", None),
        ],
    },
    {
        "scheme_id": "syn_obc_tuition_support",
        "name": {
            "en": "Demo Tuition Fee Support for OBC/VJNT/SBC Students (SYNTHETIC)",
            "mr": "इतर मागास/विजाभज/विमाप्र विद्यार्थ्यांसाठी शिक्षण शुल्क सहाय्य (डेमो, कृत्रिम)",
            "hi": "ओबीसी/वीजेएनटी/एसबीसी छात्रों के लिए शिक्षण शुल्क सहायता (डेमो, कृत्रिम)",
        },
        "benefit": ("Reimbursement of tuition fees.", 15000, True),
        "rules": [
            (
                "r1",
                "category",
                "in",
                ["OBC", "VJNT", "SBC"],
                "The student must belong to the OBC, VJNT or SBC category.",
            ),
            (
                "r2",
                "annual_family_income",
                "<=",
                800000,
                "The annual family income must be Rs. 8,00,000 or less.",
            ),
            (
                "r3",
                "admission_type",
                "==",
                "cap",
                "Admission must have been taken through the centralised admission process.",
            ),
            (
                "r4",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                "The student must be enrolled in a diploma, undergraduate or postgraduate "
                "course.",
            ),
        ],
        "documents": [
            ("caste_certificate", None),
            ("caste_validity_certificate", None),
            ("income_certificate", "current_or_previous"),
            ("admission_letter", None),
        ],
    },
    {
        "scheme_id": "syn_ews_fee_support",
        "name": {
            "en": "Demo Fee Support for EWS and Open Category Students (SYNTHETIC)",
            "mr": "आर्थिकदृष्ट्या दुर्बल व खुल्या प्रवर्गातील विद्यार्थ्यांसाठी शुल्क सहाय्य (डेमो, कृत्रिम)",
            "hi": "ईडब्ल्यूएस और सामान्य वर्ग के छात्रों के लिए शुल्क सहायता (डेमो, कृत्रिम)",
        },
        "benefit": ("Half of the tuition fee is reimbursed.", 20000, True),
        "rules": [
            (
                "r1",
                "category",
                "in",
                ["EWS", "OPEN", "SEBC"],
                "The student must belong to the EWS, SEBC or open category.",
            ),
            (
                "r2",
                "annual_family_income",
                "<=",
                800000,
                "The annual family income must not exceed Rs. 8,00,000.",
            ),
            (
                "r3",
                "admission_type",
                "==",
                "cap",
                "Admission must be through the centralised admission process.",
            ),
            (
                "r4",
                "institution_type",
                "in",
                ["government", "aided", "unaided"],
                "The institution must be a government, aided or unaided institution.",
            ),
        ],
        "documents": [
            ("income_certificate", "current_or_previous"),
            ("admission_letter", None),
            ("domicile_certificate", None),
        ],
    },
    {
        "scheme_id": "syn_disability_support",
        "name": {
            "en": "Demo Scholarship for Students with Disabilities (SYNTHETIC)",
            "mr": "दिव्यांग विद्यार्थ्यांसाठी शिष्यवृत्ती (डेमो, कृत्रिम)",
            "hi": "दिव्यांग छात्रों के लिए छात्रवृत्ति (डेमो, कृत्रिम)",
        },
        "benefit": ("Yearly scholarship and reader allowance.", 12000, True),
        "rules": [
            (
                "r1",
                "disability_percentage",
                ">=",
                40,
                "The student must have a disability of at least 40 percent.",
            ),
            (
                "r2",
                "course_level",
                "in",
                ["ssc", "hsc", "diploma", "ug", "pg", "phd"],
                "The student must be enrolled in a recognised course.",
            ),
        ],
        "documents": [("disability_certificate", None), ("aadhaar", None)],
    },
    {
        "scheme_id": "syn_hostel_allowance",
        "name": {
            "en": "Demo Hostel Allowance (SYNTHETIC)",
            "mr": "वसतिगृह भत्ता (डेमो, कृत्रिम)",
            "hi": "छात्रावास भत्ता (डेमो, कृत्रिम)",
        },
        "benefit": ("Monthly hostel allowance paid yearly.", 10000, True),
        "rules": [
            ("r1", "is_hosteller", "==", True, "The student must be staying in a hostel."),
            (
                "r2",
                "annual_family_income",
                "<=",
                600000,
                "The annual family income must not exceed Rs. 6,00,000.",
            ),
        ],
        "any_rules": [
            (
                "r3",
                "category",
                "in",
                ["SC", "ST", "VJNT"],
                "Students of the SC, ST or VJNT categories are eligible.",
            ),
            ("r4", "gender", "==", "female", "Female students of any category are also eligible."),
        ],
        "documents": [("hostel_certificate", None), ("income_certificate", "current_or_previous")],
    },
    {
        "scheme_id": "syn_research_fellowship",
        "name": {
            "en": "Demo Research Fellowship (SYNTHETIC)",
            "mr": "संशोधन अधिछात्रवृत्ती (डेमो, कृत्रिम)",
            "hi": "शोध अध्येतावृत्ति (डेमो, कृत्रिम)",
        },
        "benefit": ("Monthly fellowship for doctoral research.", None, False),
        "rules": [
            ("r1", "course_level", "==", "phd", "The applicant must be registered for a Ph.D."),
            ("r2", "age", "<=", 35, "The applicant must not be older than 35 years."),
            (
                "r3",
                "previous_marks_percentage",
                ">=",
                55,
                "The applicant must have at least 55 percent marks at the postgraduate level.",
            ),
        ],
        "documents": [("aadhaar", None), ("marksheet", None), ("bonafide_certificate", None)],
    },
    {
        "scheme_id": "syn_first_year_merit",
        "name": {
            "en": "Demo First-Year Merit Award (SYNTHETIC)",
            "mr": "प्रथम वर्ष गुणवत्ता पुरस्कार (डेमो, कृत्रिम)",
            "hi": "प्रथम वर्ष मेरिट पुरस्कार (डेमो, कृत्रिम)",
        },
        "benefit": ("One-time merit award.", 5000, True),
        "rules": [
            ("r1", "course_year", "==", 1, "The award is only for students in the first year."),
            (
                "r2",
                "previous_marks_percentage",
                "between",
                [75, 100],
                "The student must have scored between 75 and 100 percent marks.",
            ),
        ],
        "not_rule": (
            "r3",
            "admission_type",
            "==",
            "management",
            "Students admitted through the management quota are not eligible.",
        ),
        "unmapped": "The student must not be receiving any other scholarship.",
        "documents": [("marksheet", None), ("admission_letter", None)],
    },
]


def build(defn: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (scheme DSL dict, synthetic GR text dict) for one definition."""
    sid = defn["scheme_id"]
    gr_id = f"gr_{sid}"
    children: list[dict[str, Any]] = [
        cond(r[0], r[1], r[2], r[3], gr_id, r[4]) for r in defn["rules"]
    ]
    sentences = [r[4] for r in defn["rules"]]
    if "any_rules" in defn:
        children.append(
            {"id": "g_any", "any": [cond(*r[:4], gr_id, r[4]) for r in defn["any_rules"]]}
        )
        sentences += [r[4] for r in defn["any_rules"]]
    if "not_rule" in defn:
        r = defn["not_rule"]
        children.append({"id": "g_not", "not": cond(r[0], r[1], r[2], r[3], gr_id, r[4])})
        sentences.append(r[4])
    unmapped = []
    if "unmapped" in defn:
        unmapped.append(
            {
                "text": defn["unmapped"],
                "reason": "no matching profile field",
                "source": {"doc_id": gr_id, "page": 2, "quote": defn["unmapped"]},
            }
        )
        sentences.append(defn["unmapped"])

    description, amount, verified = defn["benefit"]
    doc_sentences = [
        f"A copy of the {t.replace('_', ' ')} must be uploaded." for t, _ in defn["documents"]
    ]
    scheme = {
        "scheme_id": sid,
        "version": 1,
        "status": "draft",
        "synthetic": True,
        "name": defn["name"],
        "department": "Demo Department (SYNTHETIC)",
        "state": "MH",
        "beneficiary_type": ["student"],
        "benefit": {
            "description": {"en": description},
            "amount": amount,
            "amount_verified": verified,
        },
        "application_window": {"start": None, "end": None},
        "criteria": {"id": "root", "all": children},
        "required_documents": [
            {"type": t, "mandatory": True, "validity": {"financial_year": fy} if fy else None}
            for t, fy in defn["documents"]
        ],
        "unmapped_conditions": unmapped,
        "sources": [{"doc_id": gr_id, "title": f"Synthetic GR for {sid}"}],
        "extraction": {"method": "manual"},
        "official_link": None,
    }
    benefit_line = (
        f"The benefit is Rs. {amount:,} per year."
        if amount
        else "The benefit amount is " "decided separately."
    )
    gr = {
        "doc_id": gr_id,
        "scheme_id": sid,
        "title": f"GOVERNMENT RESOLUTION (SYNTHETIC DEMO): {defn['name']['en']}",
        "pages": [
            [
                "SYNTHETIC DOCUMENT FOR TESTING. NOT AN OFFICIAL GOVERNMENT RESOLUTION.",
                f"Subject: {defn['name']['en']}.",
                "Preamble: This resolution sets out the eligibility conditions for the scheme.",
                description,
                benefit_line,
            ],
            ["Eligibility conditions:", *sentences],
            ["Documents required:", *doc_sentences, "This resolution takes effect immediately."],
        ],
    }
    return scheme, gr


def scale_variants(n: int, seed: int = 7) -> list[dict[str, Any]]:
    """n synthetic schemes made by varying the base ones (for the 1000-scheme test)."""
    rng = random.Random(seed)  # noqa: S311 (reproducible test data, not crypto)
    out = []
    for i in range(n):
        base = json.loads(json.dumps(build(rng.choice(SCHEMES))[0]))
        base["scheme_id"] = f"syn_scale_{i:04d}"
        for node in base["criteria"]["all"]:
            if node.get("field") == "annual_family_income":
                node["value"] = rng.choice([200000, 250000, 300000, 600000, 800000])
        base["status"] = "published"
        out.append(base)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", type=int, default=0, help="write N variants instead")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    if args.scale:
        out = args.out or (ROOT / "backend" / "data" / "scale_schemes")
        out.mkdir(parents=True, exist_ok=True)
        for scheme in scale_variants(args.scale):
            (out / f"{scheme['scheme_id']}.json").write_text(json.dumps(scheme), "utf-8")
        print(f"Wrote {args.scale} scale-test schemes to {out}")
        return

    SCHEMES_OUT.mkdir(parents=True, exist_ok=True)
    GRS_OUT.mkdir(parents=True, exist_ok=True)
    for defn in SCHEMES:
        scheme, gr = build(defn)
        dump = json.dumps(scheme, ensure_ascii=False, indent=2) + "\n"
        (SCHEMES_OUT / f"{scheme['scheme_id']}.json").write_text(dump, "utf-8")
        gr_dump = json.dumps(gr, ensure_ascii=False, indent=2) + "\n"
        (GRS_OUT / f"{gr['doc_id']}.json").write_text(gr_dump, "utf-8")
    print(f"Wrote {len(SCHEMES)} synthetic schemes and GR texts.")


if __name__ == "__main__":
    main()
