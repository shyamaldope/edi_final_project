"""Generate the error-injection set (SPEC §13): document sets with ONE planted error.

    python scripts/generate_error_injection.py

Each set = one invented student's documents (Aadhaar with a Secure QR signed by OUR
test key, income, caste (+ validity for reserved categories), domicile, marksheet,
bonafide). Error types (one per set):
  name_mismatch, dob_mismatch, district_mismatch, wrong_financial_year, expired,
  income_above_limit, missing_validity, blurry, wrong_doc_type
plus one clean set per student (to count false alarms).

Writes backend/eval/error_injection/images/*.jpg and sets.jsonl
({"id", "person", "error", "target": {"doc_type", "field"}, "documents": [...]}).
Also writes a NEW test key pair: the public half to
backend/data/test_keys/secure_qr_TEST_public.pem; the private half is thrown away,
so nobody can sign with it later. Images are fixed by the seed; the key is not.
"""

import importlib.util
import json
import random
import sys
from pathlib import Path
from typing import Any

import qrcode
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "eval" / "error_injection"
KEY_OUT = ROOT / "backend" / "data" / "test_keys" / "secure_qr_TEST_public.pem"
sys.path.insert(0, str(ROOT / "backend"))

from app.consistency.secure_qr import build_test_payload  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "gen_docs", ROOT / "scripts" / "generate_synthetic_docs.py"
)
assert _spec and _spec.loader  # noqa: S101 (script-only import helper)
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

ERRORS = [
    "name_mismatch",
    "dob_mismatch",
    "district_mismatch",
    "wrong_financial_year",
    "expired",
    "income_above_limit",
    "missing_validity",
    "blurry",
    "wrong_doc_type",
]
SETS_PER_ERROR = 6
RESERVED = {"SC", "ST", "OBC", "VJNT", "SBC", "SEBC"}
OTHER_DISTRICT = {
    "Pune": "Satara",
    "Solapur": "Sangli",
    "Nashik": "Dhule",
    "Nagpur": "Wardha",
    "Aurangabad": "Jalna",
    "Amravati": "Akola",
    "Thane": "Palghar",
    "Kolhapur": "Ratnagiri",
}
SURNAMES = [
    "Jadhav",
    "Shinde",
    "More",
    "Kulkarni",
    "Chavan",
    "Bhosale",
    "Wagh",
    "Salunkhe",
]


def category_of(person: int) -> str:
    category: str = gen.PEOPLE[person][6]
    return gen.CATEGORY_CODE.get(category, category)


def qr_image(person: int, last4: str, key: rsa.RSAPrivateKey) -> Image.Image:
    name, _, dob, gender, district = gen.PEOPLE[person][:5]
    fields = {
        "indicator": "3",
        "reference_id": f"{last4}20261206101010",
        "name": name,
        "dob": dob.replace("/", "-"),
        "gender": gender[0],
        "district": district,
        "state": "Maharashtra",
    }
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2)
    qr.add_data(build_test_payload(fields, key))
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    return image.resize((340, 340), Image.NEAREST)


def validity_doc(person: int, rng: random.Random) -> tuple[str, list[str], dict[str, Any]]:
    name, _, _, _, _, caste, category = gen.PEOPLE[person][:7]
    issued = f"{rng.randint(1, 28):02d}/05/2026"
    lines = [
        f"Certificate No.: CVC/{rng.randint(1000, 9999)}",
        f"Name: {name}",
        f"Caste: {caste}",
        f"Category: {category}",
        "Issued by: Caste Scrutiny Committee (SYNTHETIC)",
        f"Date of Issue: {issued}",
    ]
    truth = {
        "name": name,
        "caste": caste,
        "category": category_of(person),
        "issue_date": gen.iso(issued),
    }
    return "CASTE VALIDITY CERTIFICATE", lines, truth


def replace_line(lines: list[str], label: str, new_value: str) -> list[str]:
    return [f"{label}: {new_value}" if line.startswith(f"{label}:") else line for line in lines]


class Writer:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.count = 0

    def save(
        self,
        title: str,
        lines: list[str],
        condition: str,
        extra: Image.Image | None = None,
        blur: float = 0.0,
    ) -> str:
        image = gen.draw(title, lines, None)
        if extra is not None:
            image.paste(extra, (600, 760))
        image = gen.apply(image, condition, self.rng)
        if blur:
            image = image.filter(ImageFilter.GaussianBlur(blur))
        name = f"e{self.count:03d}.jpg"
        image.save(OUT / "images" / name, quality=85)
        self.count += 1
        return name


def base_documents(person: int, w: Writer, key: rsa.RSAPrivateKey) -> dict[str, dict[str, Any]]:
    """The student's correct documents, saved once and reused by every set."""
    rng = w.rng
    docs: dict[str, dict[str, Any]] = {}
    types = [
        "aadhaar",
        "income_certificate",
        "caste_certificate",
        "domicile_certificate",
        "marksheet",
        "bonafide_certificate",
    ]
    for dtype in types:
        title, lines, truth = gen.document(dtype, person, rng)
        condition = rng.choice(["clean", "clean", "noisy", "rotated"])
        extra = None
        if dtype == "aadhaar":
            extra = qr_image(person, str(truth["aadhaar_last4"]), key)
            condition = "clean"  # keep the QR readable; QR damage is tested separately
        docs[dtype] = {
            "doc_type": dtype,
            "file": w.save(title, lines, condition, extra),
            "title": title,
            "lines": lines,
            "truth": truth,
            "condition": condition,
        }
    if category_of(person) in RESERVED:
        title, lines, truth = validity_doc(person, rng)
        docs["caste_validity_certificate"] = {
            "doc_type": "caste_validity_certificate",
            "file": w.save(title, lines, "clean"),
            "title": title,
            "lines": lines,
            "truth": truth,
            "condition": "clean",
        }
    return docs


def inject(
    error: str, person: int, base: dict[str, dict[str, Any]], w: Writer, k: int
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Return (documents, target) for one planted error, or None if it does not
    apply to this student (missing_validity needs a reserved category)."""
    docs = {t: dict(d) for t, d in base.items()}
    name, father, dob, _, district = gen.PEOPLE[person][:5]

    def remake(dtype: str, lines: list[str], blur: float = 0.0) -> None:
        d = docs[dtype]
        d["file"] = w.save(d["title"], lines, d["condition"], blur=blur)
        d["lines"] = lines

    if error == "name_mismatch":
        first, *rest = name.split()
        if k % 2 == 0:  # a different surname: major
            new = " ".join([first, *rest[:-1], SURNAMES[(person + k) % len(SURNAMES)]])
        else:  # one letter wrong in the first name: minor
            new = " ".join([first[:-1] + ("e" if first[-1] != "e" else "a"), *rest])
        remake(
            "caste_certificate",
            replace_line(docs["caste_certificate"]["lines"], "Name", new),
        )
        target = {
            "doc_type": "caste_certificate",
            "field": "name",
            "codes": ["name_mismatch"],
        }
    elif error == "dob_mismatch":
        day, month, year = dob.split("/")
        # A different but VALID date: another year, or day and month swapped (a
        # common clerical error). The swap is only valid when the day is <= 12;
        # otherwise the day is off by one.
        if k % 2:
            new = f"{day}/{month}/{int(year) + 1}"
        elif int(day) <= 12:
            new = f"{month}/{day}/{year}"
        else:
            new = f"{int(day) - 1:02d}/{month}/{year}"
        if new == dob:
            new = f"{day}/{month}/{int(year) - 1}"
        remake(
            "domicile_certificate",
            replace_line(docs["domicile_certificate"]["lines"], "Date of Birth", new),
        )
        target = {
            "doc_type": "domicile_certificate",
            "field": "date_of_birth",
            "codes": ["date_of_birth_mismatch"],
        }
    elif error == "district_mismatch":
        remake(
            "income_certificate",
            replace_line(
                docs["income_certificate"]["lines"],
                "District",
                OTHER_DISTRICT[district],
            ),
        )
        target = {
            "doc_type": "income_certificate",
            "field": "district",
            "codes": ["district_mismatch"],
        }
    elif error == "wrong_financial_year":
        fy = ["2022-23", "2023-24", "2024-25"][k % 3]
        remake(
            "income_certificate",
            replace_line(docs["income_certificate"]["lines"], "Financial Year", fy),
        )
        target = {
            "doc_type": "income_certificate",
            "field": "financial_year",
            "codes": ["wrong_financial_year"],
        }
    elif error == "expired":
        title, lines, truth = gen.document("disability_certificate", person, w.rng)
        lines = replace_line(lines, "Valid Until", f"31/03/{2025 - k % 2}")
        docs["disability_certificate"] = {
            "doc_type": "disability_certificate",
            "title": title,
            "lines": lines,
            "truth": truth,
            "condition": "clean",
            "file": w.save(title, lines, "clean"),
        }
        target = {
            "doc_type": "disability_certificate",
            "field": "expiry_date",
            "codes": ["expired"],
        }
    elif error == "income_above_limit":
        amount = [950000, 1200000, 850000][k % 3]
        remake(
            "income_certificate",
            replace_line(
                docs["income_certificate"]["lines"],
                "Annual Family Income",
                f"Rs. {gen.fmt_rupees(amount)}/-",
            ),
        )
        target = {
            "doc_type": "income_certificate",
            "field": "annual_family_income",
            "codes": ["income_above_limit"],
        }
    elif error == "missing_validity":
        if "caste_validity_certificate" not in docs:
            return None
        del docs["caste_validity_certificate"]
        target = {
            "doc_type": "caste_certificate",
            "field": "category",
            "codes": ["caste_validity_missing"],
        }
    elif error == "blurry":
        remake("income_certificate", docs["income_certificate"]["lines"], blur=7 + k % 3)
        target = {
            "doc_type": "income_certificate",
            "field": None,
            "codes": ["quality_rejected"],
        }
    elif error == "wrong_doc_type":
        # The student uploaded a hostel certificate instead of the income certificate.
        title, lines, truth = gen.document("hostel_certificate", person, w.rng)
        docs["income_certificate"] = {
            "doc_type": "hostel_certificate",
            "title": title,
            "lines": lines,
            "truth": truth,
            "condition": "clean",
            "file": w.save(title, lines, "clean"),
        }
        target = {
            "doc_type": "income_certificate",
            "field": None,
            "codes": ["missing_document"],
        }
    else:
        raise ValueError(error)
    out = [{"doc_type": d["doc_type"], "file": d["file"]} for d in docs.values()]
    return out, target


def main() -> int:
    rng = random.Random(2027)  # noqa: S311 (reproducible synthetic data)
    (OUT / "images").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "images").glob("*.jpg"):
        old.unlink()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    KEY_OUT.parent.mkdir(parents=True, exist_ok=True)
    KEY_OUT.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )

    w = Writer(rng)
    bases = {p: base_documents(p, w, key) for p in range(len(gen.PEOPLE))}
    sets: list[dict[str, Any]] = []
    for p, base in bases.items():
        sets.append(
            {
                "id": f"s{len(sets):03d}",
                "person": p,
                "error": "none",
                "target": None,
                "documents": [
                    {"doc_type": d["doc_type"], "file": d["file"]} for d in base.values()
                ],
            }
        )
    for error in ERRORS:
        made, p = 0, 0
        while made < SETS_PER_ERROR and p < 3 * len(gen.PEOPLE):
            result = inject(error, p % len(gen.PEOPLE), bases[p % len(gen.PEOPLE)], w, made)
            p += 1
            if result is None:
                continue
            documents, target = result
            sets.append(
                {
                    "id": f"s{len(sets):03d}",
                    "person": (p - 1) % len(gen.PEOPLE),
                    "error": error,
                    "target": target,
                    "documents": documents,
                }
            )
            made += 1
    with (OUT / "sets.jsonl").open("w", encoding="utf-8") as fh:
        for row in sets:
            fh.write(json.dumps(row) + "\n")
    print(f"Wrote {len(sets)} sets, {w.count} images to {OUT}; public test key to {KEY_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
