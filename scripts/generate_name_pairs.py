"""Generate backend/eval/name_pairs.csv: labelled name pairs for the name matcher.

    python scripts/generate_name_pairs.py

Each row: name_a, name_b, label (same/different), kind (how the pair was made).
All names are invented combinations of common Maharashtrian first names and
surnames; Devanagari spellings were written by hand for this project (they should
be checked by a Marathi speaker). Labels come from how each pair was built, so
the set tests the cases we thought of; it is not a sample of real certificates.
Fixed seed: the same file every run.
"""

import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "eval" / "name_pairs.csv"

# (English, Devanagari)
FIRST = [
    ("Priya", "प्रिया"),
    ("Rahul", "राहुल"),
    ("Sneha", "स्नेहा"),
    ("Amit", "अमित"),
    ("Kavita", "कविता"),
    ("Sachin", "सचिन"),
    ("Pooja", "पूजा"),
    ("Imran", "इम्रान"),
    ("Ganesh", "गणेश"),
    ("Sunita", "सुनीता"),
    ("Vijay", "विजय"),
    ("Anil", "अनिल"),
    ("Ramesh", "रमेश"),
    ("Swati", "स्वाती"),
    ("Mahesh", "महेश"),
    ("Rohini", "रोहिणी"),
    ("Nitin", "नितीन"),
    ("Komal", "कोमल"),
    ("Sagar", "सागर"),
    ("Ashwini", "अश्विनी"),
]
SURNAME = [
    ("Patil", "पाटील"),
    ("Kamble", "कांबळे"),
    ("Pawar", "पवार"),
    ("Deshmukh", "देशमुख"),
    ("Gaikwad", "गायकवाड"),
    ("Pardhi", "पारधी"),
    ("Joshi", "जोशी"),
    ("Shaikh", "शेख"),
    ("Jadhav", "जाधव"),
    ("Shinde", "शिंदे"),
    ("More", "मोरे"),
    ("Kulkarni", "कुलकर्णी"),
    ("Chavan", "चव्हाण"),
    ("Bhosale", "भोसले"),
    ("Salunkhe", "साळुंखे"),
    ("Wagh", "वाघ"),
]
# Spellings of the same name that really occur on different certificates.
SPELLING = {
    "Pooja": "Puja",
    "Shaikh": "Shekh",
    "Gaikwad": "Gaekwad",
    "Deshmukh": "Deshmuk",
    "Kamble": "Kambale",
    "Pawar": "Powar",
    "Bhosale": "Bhosle",
    "Ashwini": "Aswini",
    "Sunita": "Suneeta",
    "Nitin": "Niteen",
    "Salunkhe": "Salunke",
}
# Different names that look alike.
LOOKALIKE = {
    "Sneha": "Snehal",
    "Amit": "Amol",
    "Rahul": "Ravi",
    "Priya": "Pratiksha",
    "Sagar": "Samir",
    "Komal": "Kajal",
    "Ganesh": "Girish",
    "Mahesh": "Manish",
    "Patil": "Pawar",
    "More": "Mane",
    "Jadhav": "Jagtap",
    "Shinde": "Shirke",
}
OCR_SWAPS = [("l", "i"), ("m", "rn"), ("e", "c"), ("a", "o"), ("h", "b"), ("i", "l")]


def person(
    rng: random.Random,
) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    first = rng.choice(FIRST)
    middle = rng.choice([f for f in FIRST if f != first])  # father's first name
    return first, middle, rng.choice(SURNAME)


def full(p: tuple[tuple[str, str], ...], script: int = 0) -> str:
    return " ".join(part[script] for part in p)


def ocr_typo(name: str, rng: random.Random) -> str:
    for _ in range(20):
        a, b = rng.choice(OCR_SWAPS)
        positions = [i for i, ch in enumerate(name) if ch == a and i > 0]
        if positions:
            i = rng.choice(positions)
            return name[:i] + b + name[i + 1 :]
    return name + "e"


def main() -> None:
    rng = random.Random(2026)  # noqa: S311 (reproducible synthetic data)
    rows: list[tuple[str, str, str, str]] = []

    def add(a: str, b: str, label: str, kind: str) -> None:
        if a != b:
            rows.append((a, b, label, kind))

    for _ in range(12):
        p = person(rng)
        f, m, s = p
        name = full(p)
        add(name.upper(), name, "same", "case")
        add(f"{s[0]} {f[0]} {m[0]}", name, "same", "word_order")
        add(f"{f[0][0]}. {m[0][0]}. {s[0]}", name, "same", "initials")
        add(f"{f[0]} {m[0][0]}. {s[0]}", name, "same", "middle_initial")
        add(full(p, 1), name, "same", "devanagari")
        add(f"Kum. {name}", name, "same", "title")
        add(ocr_typo(name, rng), name, "same", "ocr_typo")
        add(f"{f[0]} {s[0]}", name, "same", "missing_middle")
        variant = " ".join(SPELLING.get(part[0], part[0]) for part in p)
        add(variant, name, "same", "spelling")

        other = person(rng)
        add(full(other), name, "different", "different_person")
        sibling_first = rng.choice([x for x in FIRST if x not in (f, m)])
        add(full((sibling_first, m, s)), name, "different", "sibling")
        add(
            full((f, m, rng.choice([x for x in SURNAME if x != s]))),
            name,
            "different",
            "other_surname",
        )
        if f[0] in LOOKALIKE or s[0] in LOOKALIKE:
            look = " ".join(LOOKALIKE.get(part[0], part[0]) for part in p)
            add(look, name, "different", "lookalike")
        add(full((sibling_first, m, s), 1), name, "different", "devanagari_different")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["name_a", "name_b", "label", "kind"])
        writer.writerows(rows)
    same = sum(r[2] == "same" for r in rows)
    print(f"Wrote {len(rows)} pairs ({same} same, {len(rows) - same} different) to {OUT}")


if __name__ == "__main__":
    main()
