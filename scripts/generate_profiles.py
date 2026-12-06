"""Generate backend/eval/profiles.jsonl: 100 synthetic profiles + the correct result
for every synthetic scheme (SPEC §13 dataset).

The expected results come from an ORACLE written here by hand with plain `if`
statements, one function per scheme, without importing the rule engine. The
evaluation then compares the engine against this oracle. A disagreement means a
bug in one of them, which a person then inspects.

    python scripts/generate_profiles.py
"""

import json
import random
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "eval" / "profiles.jsonl"
AS_OF = "2026-12-06"  # FY 2026-27; previous FY 2025-26
CURRENT_FY, PREVIOUS_FY = "2026-27", "2025-26"

P, F, U = "pass", "fail", "unknown"
Values = dict[str, Any]


# ---------------------------------------------------------------- tiny 3-valued helpers


def test(v: Values, field: str, check: Callable[[Any], bool]) -> str:
    if v.get(field) is None:
        return U
    return P if check(v[field]) else F


def all_of(*results: str) -> str:
    return F if F in results else (U if U in results else P)


def any_of(*results: str) -> str:
    return P if P in results else (U if U in results else F)


def age(v: Values) -> int | None:
    if v.get("date_of_birth") is None:
        return None
    dob, today = date.fromisoformat(v["date_of_birth"]), date.fromisoformat(AS_OF)
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


# ---------------------------------------------------------------- oracle per scheme

ORACLE: dict[str, Callable[[Values], str]] = {
    "syn_women_engineering_merit": lambda v: all_of(
        test(v, "gender", lambda x: x == "female"),
        test(v, "course_stream", lambda x: x == "engineering"),
        test(v, "previous_marks_percentage", lambda x: x >= 60),
        test(v, "annual_family_income", lambda x: x <= 800000),
        test(v, "domicile_state", lambda x: x == "MH"),
    ),
    "syn_sc_st_postmatric": lambda v: all_of(
        test(v, "category", lambda x: x in ("SC", "ST")),
        test(v, "annual_family_income", lambda x: x <= 250000),
        test(v, "course_level", lambda x: x in ("hsc", "diploma", "ug", "pg", "phd")),
        test(v, "domicile_state", lambda x: x == "MH"),
    ),
    "syn_obc_tuition_support": lambda v: all_of(
        test(v, "category", lambda x: x in ("OBC", "VJNT", "SBC")),
        test(v, "annual_family_income", lambda x: x <= 800000),
        test(v, "admission_type", lambda x: x == "cap"),
        test(v, "course_level", lambda x: x in ("diploma", "ug", "pg")),
    ),
    "syn_ews_fee_support": lambda v: all_of(
        test(v, "category", lambda x: x in ("EWS", "OPEN", "SEBC")),
        test(v, "annual_family_income", lambda x: x <= 800000),
        test(v, "admission_type", lambda x: x == "cap"),
        test(v, "institution_type", lambda x: x in ("government", "aided", "unaided")),
    ),
    "syn_disability_support": lambda v: all_of(
        test(v, "disability_percentage", lambda x: x >= 40),
        test(v, "course_level", lambda x: x in ("ssc", "hsc", "diploma", "ug", "pg", "phd")),
    ),
    "syn_hostel_allowance": lambda v: all_of(
        test(v, "is_hosteller", lambda x: x is True),
        test(v, "annual_family_income", lambda x: x <= 600000),
        any_of(
            test(v, "category", lambda x: x in ("SC", "ST", "VJNT")),
            test(v, "gender", lambda x: x == "female"),
        ),
    ),
    "syn_research_fellowship": lambda v: all_of(
        test(v, "course_level", lambda x: x == "phd"),
        U if age(v) is None else (P if age(v) <= 35 else F),  # type: ignore[operator]
        test(v, "previous_marks_percentage", lambda x: x >= 55),
    ),
    "syn_first_year_merit": lambda v: all_of(
        test(v, "course_year", lambda x: x == 1),
        test(v, "previous_marks_percentage", lambda x: 75 <= x <= 100),
        {P: F, F: P, U: U}[test(v, "admission_type", lambda x: x == "management")],
    ),
}

FY_RULE_DOCS = {"income_certificate"}  # documents with a current_or_previous FY rule


def required_docs(scheme_id: str) -> list[str]:
    path = ROOT / "backend" / "data" / "synthetic_schemes" / f"{scheme_id}.json"
    data = json.loads(path.read_text("utf-8"))
    return [d["type"] for d in data["required_documents"]]


def doc_ok(doc: dict[str, Any]) -> bool:
    if any(i["severity"] == "fail" for i in doc.get("issues", [])):
        return False
    if doc["type"] in FY_RULE_DOCS and doc.get("financial_year") not in (CURRENT_FY, PREVIOUS_FY):
        return False
    return not (doc.get("expiry_date") and doc["expiry_date"] < AS_OF)


def expected_status(scheme_id: str, values: Values, docs: list[dict[str, Any]]) -> str:
    criteria = ORACLE[scheme_id](values)
    if criteria == F:
        return "NOT_ELIGIBLE"
    if criteria == U:
        return "CANNOT_DECIDE"
    for dtype in required_docs(scheme_id):
        if not any(doc_ok(d) for d in docs if d["type"] == dtype):
            return "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    return "ELIGIBLE"


# ---------------------------------------------------------------- profile generation

ALL_DOC_TYPES = [
    "aadhaar", "income_certificate", "caste_certificate", "caste_validity_certificate",
    "domicile_certificate", "marksheet", "bonafide_certificate", "admission_letter",
    "disability_certificate", "hostel_certificate",
]  # fmt: skip


def random_dob(rng: random.Random) -> str:
    year, month, day = rng.randint(1985, 2008), rng.randint(1, 12), rng.randint(1, 28)
    return f"{year}-{month:02d}-{day:02d}"


def random_values(rng: random.Random) -> Values:
    values: Values = {
        "gender": rng.choice(["female", "male"]),
        "category": rng.choice(["SC", "ST", "OBC", "VJNT", "SBC", "EWS", "OPEN", "SEBC"]),
        "annual_family_income": rng.choice([90000, 180000, 250000, 400000, 600000, 790000, 950000]),
        "domicile_state": rng.choice(["MH", "MH", "MH", "OTHER"]),
        "course_level": rng.choice(["hsc", "diploma", "ug", "ug", "pg", "phd"]),
        "course_stream": rng.choice(["engineering", "arts", "science", "commerce", "medical"]),
        "course_year": rng.randint(1, 4),
        "admission_type": rng.choice(["cap", "cap", "institute_level", "management"]),
        "institution_type": rng.choice(["government", "aided", "unaided", "private"]),
        "previous_marks_percentage": rng.choice([45.0, 55.0, 59.5, 60.0, 74.0, 75.0, 88.5]),
        "is_hosteller": rng.random() < 0.4,
        "date_of_birth": random_dob(rng),
    }
    if rng.random() < 0.15:
        values["disability_percentage"] = rng.choice([20, 39, 40, 75])
    # Sometimes a field is missing (document not uploaded yet).
    for field in ("annual_family_income", "category", "admission_type"):
        if rng.random() < 0.1:
            del values[field]
    return values


def random_docs(rng: random.Random) -> list[dict[str, Any]]:
    docs = []
    for i, dtype in enumerate(ALL_DOC_TYPES):
        if rng.random() < 0.85:
            doc: dict[str, Any] = {"document_id": f"d{i}", "type": dtype}
            if dtype == "income_certificate":
                doc["financial_year"] = rng.choice(
                    [CURRENT_FY, PREVIOUS_FY, PREVIOUS_FY, "2024-25"]
                )
            if dtype == "disability_certificate" and rng.random() < 0.3:
                doc["expiry_date"] = "2026-01-31"
            if rng.random() < 0.08:
                doc["issues"] = [{"code": "name_mismatch", "severity": "fail"}]
            docs.append(doc)
    return docs


def boundary_profiles() -> list[tuple[str, Values]]:
    """limit-1 / limit / limit+1 for every numeric rule, other fields set to pass."""
    base: Values = {
        "gender": "female", "category": "SC", "annual_family_income": 100000,
        "domicile_state": "MH", "course_level": "ug", "course_stream": "engineering",
        "course_year": 1, "admission_type": "cap", "institution_type": "government",
        "previous_marks_percentage": 80.0, "is_hosteller": True, "date_of_birth": "2005-06-15",
        "disability_percentage": 50,
    }  # fmt: skip
    cases: list[tuple[str, Values]] = []
    for field, limit, step in [
        ("annual_family_income", 250000, 1),
        ("annual_family_income", 600000, 1),
        ("annual_family_income", 800000, 1),
        ("previous_marks_percentage", 60, 0.5),
        ("previous_marks_percentage", 75, 0.5),
        ("previous_marks_percentage", 100, 0.5),
        ("disability_percentage", 40, 0.5),
    ]:
        for value in (limit - step, limit, limit + step):
            cases.append((f"boundary:{field}={value}", {**base, field: value}))
    # Age boundary for the fellowship: exactly 35 on AS_OF, one day younger/older.
    for dob in ("1991-12-06", "1991-12-07", "1991-12-05", "1990-12-06"):
        cases.append((f"boundary:dob={dob}", {**base, "course_level": "phd", "date_of_birth": dob}))
    return cases


def main() -> None:
    rng = random.Random(2026)  # noqa: S311 (reproducible test data)
    full_docs = [
        {"document_id": f"d{i}", "type": t, "financial_year": PREVIOUS_FY}
        for i, t in enumerate(ALL_DOC_TYPES)
    ]
    rows: list[dict[str, Any]] = []
    for label, values in boundary_profiles():
        rows.append({"label": label, "values": values, "documents": full_docs})
    while len(rows) < 100:
        rows.append(
            {"label": f"random:{len(rows)}", "values": random_values(rng),
             "documents": random_docs(rng)}
        )  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for i, row in enumerate(rows):
            row["id"] = f"p{i:03d}"
            row["as_of"] = AS_OF
            row["expected"] = {
                sid: expected_status(sid, row["values"], row["documents"]) for sid in ORACLE
            }
            fh.write(json.dumps(row) + "\n")
    print(f"Wrote {len(rows)} profiles to {OUT}")


if __name__ == "__main__":
    main()
