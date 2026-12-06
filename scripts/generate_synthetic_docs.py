"""Generate the synthetic document set (SPEC §13 `docs_synthetic/`).

    python scripts/generate_synthetic_docs.py

Writes backend/eval/docs_synthetic/<id>.jpg + labels.jsonl (true field values).
Every image says SYNTHETIC SAMPLE. All people, numbers and offices are invented;
the Aadhaar-like card uses a made-up number and is labelled NOT A REAL AADHAAR.

Conditions (one per document, round-robin): clean, rotated, noisy, blurred, dark,
glare (a bright reflection on slightly grey paper).
Two extra images (heavy blur, very dark) must be REJECTED by the quality check.
Some documents get a Marathi title line (values stay in English, as on many
bilingual Maharashtra certificates). Needs fonts: Arial (Latin) and Nirmala UI
(Devanagari) on Windows, else DejaVu fonts. Fixed seed: same output every run.
"""

import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "eval" / "docs_synthetic"
W, H = 1000, 1300

FONT_CANDIDATES = {
    "latin": ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "bold": [
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "deva": [
        "C:/Windows/Fonts/Nirmala.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    ],
}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES[kind]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    raise SystemExit(f"No {kind} font found; install DejaVu/Noto fonts or run on Windows.")


PEOPLE = [
    # name, father, dob, gender, district, caste, category, income, marks, course
    (
        "Priya Sunil Patil",
        "Sunil Patil",
        "15/06/2005",
        "Female",
        "Pune",
        "Maratha",
        "SEBC",
        240000,
        78.40,
        ("B.E. (Engineering)", "ug", "engineering", 1),
    ),
    (
        "Rahul Dnyaneshwar Kamble",
        "Dnyaneshwar Kamble",
        "02/11/2004",
        "Male",
        "Solapur",
        "Mahar",
        "Scheduled Caste (SC)",
        180000,
        64.00,
        ("B.Sc. (Science)", "ug", "science", 2),
    ),
    (
        "Sneha Ramesh Pawar",
        "Ramesh Pawar",
        "21/01/2006",
        "Female",
        "Nashik",
        "Banjara",
        "VJNT",
        450000,
        88.20,
        ("Diploma in Engineering", "diploma", "engineering", 1),
    ),
    (
        "Amit Vijay Deshmukh",
        "Vijay Deshmukh",
        "09/09/2003",
        "Male",
        "Nagpur",
        "Kunbi",
        "OBC",
        760000,
        59.50,
        ("B.Com. (Commerce)", "ug", "commerce", 3),
    ),
    (
        "Kavita Ganesh Gaikwad",
        "Ganesh Gaikwad",
        "30/03/2005",
        "Female",
        "Aurangabad",
        "Matang",
        "Scheduled Caste (SC)",
        95000,
        72.75,
        ("B.A. (Arts)", "ug", "arts", 1),
    ),
    (
        "Sachin Baburao Pardhi",
        "Baburao Pardhi",
        "17/07/2002",
        "Male",
        "Amravati",
        "Pardhi",
        "Scheduled Tribe (ST)",
        120000,
        55.00,
        ("M.Sc. (Science)", "pg", "science", 1),
    ),
    (
        "Pooja Anil Joshi",
        "Anil Joshi",
        "05/12/2005",
        "Female",
        "Thane",
        "Brahmin",
        "EWS",
        610000,
        91.00,
        ("B.E. (Engineering)", "ug", "engineering", 2),
    ),
    (
        "Imran Salim Shaikh",
        "Salim Shaikh",
        "12/04/2004",
        "Male",
        "Kolhapur",
        "Momin",
        "OBC",
        330000,
        67.60,
        ("B.Pharm. (Pharmacy)", "ug", "pharmacy", 1),
    ),
]
CATEGORY_CODE = {"Scheduled Caste (SC)": "SC", "Scheduled Tribe (ST)": "ST"}
DOC_TYPES = [
    "aadhaar",
    "income_certificate",
    "caste_certificate",
    "marksheet",
    "bonafide_certificate",
]
EXTRA = {
    0: "disability_certificate",
    2: "hostel_certificate",
    4: "domicile_certificate",
    6: "admission_letter",
}
CONDITIONS = ["clean", "rotated", "noisy", "blurred", "dark", "glare"]
MARATHI_TITLES = {
    "income_certificate": "उत्पन्नाचा दाखला",
    "caste_certificate": "जातीचे प्रमाणपत्र",
    "domicile_certificate": "अधिवास प्रमाणपत्र",
}


def fmt_rupees(amount: int) -> str:
    s = str(amount)
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join([*groups, tail]) if groups else tail


def iso(d: str) -> str:
    day, month, year = d.split("/")
    return f"{year}-{month}-{day}"


def document(dtype: str, i: int, rng: random.Random) -> tuple[str, list[str], dict[str, object]]:
    """(title, body lines, true field values) for one document."""
    name, father, dob, gender, district, caste, category, income, marks, course = PEOPLE[i]
    cat = CATEGORY_CODE.get(category, category)
    number = f"{rng.randint(1000, 9999)}/{rng.randint(10000, 99999)}"
    issued = f"{rng.randint(1, 28):02d}/{rng.choice(['04', '05', '06', '07'])}/2026"
    truth: dict[str, object] = {"name": name}
    if dtype == "aadhaar":
        last4 = f"{rng.randint(1000, 9999)}"
        lines = [
            "SYNTHETIC SAMPLE - NOT A REAL AADHAAR",
            f"Name: {name}",
            f"DOB: {dob}",
            f"Gender: {gender}",
            f"Aadhaar No.: {rng.randint(2000, 9999)} {rng.randint(1000, 9999)} {last4}",
        ]
        truth |= {"date_of_birth": iso(dob), "gender": gender.lower(), "aadhaar_last4": last4}
        return "AADHAAR (DEMO)", lines, truth
    if dtype == "income_certificate":
        lines = [
            f"Certificate No.: INC/{number}",
            f"Name: {name}",
            f"Father's Name: {father}",
            f"District: {district}",
            f"Annual Family Income: Rs. {fmt_rupees(income)}/-",
            "Financial Year: 2025-26",
            f"Date of Issue: {issued}",
            "Issued by: Tahsildar (SYNTHETIC OFFICE)",
        ]
        truth |= {
            "father_name": father,
            "district": district,
            "annual_family_income": income,
            "financial_year": "2025-26",
            "issue_date": iso(issued),
        }
        return "INCOME CERTIFICATE", lines, truth
    if dtype == "caste_certificate":
        lines = [
            f"Certificate No.: CST/{number}",
            f"Name: {name}",
            f"Father's Name: {father}",
            f"Caste: {caste}",
            f"Category: {category}",
            f"District: {district}",
            f"Date of Issue: {issued}",
            "Issued by: Sub-Divisional Officer (SYNTHETIC)",
        ]
        truth |= {
            "father_name": father,
            "caste": caste,
            "category": cat,
            "district": district,
            "issue_date": iso(issued),
        }
        return "CASTE CERTIFICATE", lines, truth
    if dtype == "domicile_certificate":
        lines = [
            f"Certificate No.: DOM/{number}",
            f"Name: {name}",
            f"Date of Birth: {dob}",
            "Domicile: Maharashtra",
            f"District: {district}",
            f"Date of Issue: {issued}",
        ]
        truth |= {
            "date_of_birth": iso(dob),
            "domicile_state": "MH",
            "district": district,
            "issue_date": iso(issued),
        }
        return "DOMICILE CERTIFICATE", lines, truth
    if dtype == "marksheet":
        lines = [
            f"Seat No.: {rng.choice('ABCDEFGH')}{rng.randint(100000, 999999)}",
            f"Name: {name}",
            "Examination: HSC March 2026",
            f"Percentage: {marks:.2f}%",
            "Result: PASS",
        ]
        truth |= {"previous_marks_percentage": round(marks, 2)}
        return "STATEMENT OF MARKS", lines, truth
    course_name, level, stream, year = course
    year_word = ["First", "Second", "Third", "Fourth"][year - 1]
    if dtype == "bonafide_certificate":
        kind = ["Government", "Aided", "Unaided"][i % 3]
        lines = [
            f"Name: {name}",
            "Institution: Demo College of Studies (SYNTHETIC)",
            f"Institution Type: {kind}",
            f"Course: {course_name}",
            f"Year: {year_word} Year",
            "Academic Year: 2026-27",
            f"Date of Issue: {issued}",
        ]
        truth |= {
            "institution_type": kind.lower(),
            "course_level": level,
            "course_stream": stream,
            "course_year": year,
            "issue_date": iso(issued),
        }
        return "BONAFIDE CERTIFICATE", lines, truth
    if dtype == "admission_letter":
        lines = [
            f"Name: {name}",
            f"Course: {course_name}",
            f"Year: {year_word} Year",
            "Admission Type: CAP (Centralised Admission Process)",
            f"Date of Issue: {issued}",
        ]
        truth |= {
            "course_level": level,
            "course_stream": stream,
            "course_year": year,
            "admission_type": "cap",
            "issue_date": iso(issued),
        }
        return "ADMISSION LETTER", lines, truth
    if dtype == "disability_certificate":
        lines = [
            f"Certificate No.: DIS/{number}",
            f"Name: {name}",
            "Disability Percentage: 45%",
            f"Date of Issue: {issued}",
            "Valid Until: 31/03/2029",
        ]
        truth |= {
            "disability_percentage": 45.0,
            "issue_date": iso(issued),
            "expiry_date": "2029-03-31",
        }
        return "DISABILITY CERTIFICATE", lines, truth
    lines = [
        f"Name: {name}",
        "Hostel: Demo Boys/Girls Hostel (SYNTHETIC)",
        "Hostel Resident: Yes",
        "Academic Year: 2026-27",
        f"Date of Issue: {issued}",
    ]
    truth |= {"is_hosteller": True, "issue_date": iso(issued)}
    return "HOSTEL CERTIFICATE", lines, truth


def draw(title: str, lines: list[str], marathi: str | None) -> Image.Image:
    img = Image.new("RGB", (W, H), (250, 249, 245))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, W - 20, H - 20], outline=(60, 60, 60), width=3)
    d.text(
        (W / 2, 70),
        "GOVERNMENT OF MAHARASHTRA (SYNTHETIC SAMPLE)",
        font=font("bold", 26),
        fill=(20, 20, 20),
        anchor="mm",
    )
    y = 130
    if marathi:
        d.text((W / 2, y), marathi, font=font("deva", 34), fill=(20, 20, 20), anchor="mm")
        y += 55
    d.text((W / 2, y), title, font=font("bold", 34), fill=(20, 20, 20), anchor="mm")
    y += 90
    body = font("latin", 28)
    for line in lines:
        d.text((70, y), line, font=body, fill=(15, 15, 15))
        y += 62
    d.text(
        (70, H - 110),
        "This is a synthetic test document for a student project.",
        font=font("latin", 20),
        fill=(90, 90, 90),
    )
    return img


def apply(img: Image.Image, condition: str, rng: random.Random) -> Image.Image:
    if condition == "rotated":
        return img.rotate(
            rng.uniform(2.0, 4.0) * rng.choice([-1, 1]), expand=True, fillcolor=(120, 120, 120)
        )
    if condition == "noisy":
        arr = np.asarray(img, dtype=np.int16) + np.random.default_rng(rng.randint(0, 9999)).normal(
            0, 14, (H, W, 3)
        )
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    if condition == "blurred":
        return img.filter(ImageFilter.GaussianBlur(1.2))
    if condition == "dark":
        return Image.fromarray((np.asarray(img, dtype=np.float32) * 0.55).astype(np.uint8))
    if condition == "glare":
        arr = np.asarray(img, dtype=np.float32) * 0.86  # paper a little grey, like a photo
        yy, xx = np.mgrid[0:H, 0:W]
        cx, cy = rng.uniform(0.6, 0.8) * W, rng.uniform(0.25, 0.75) * H
        spot = ((xx - cx) / 190) ** 2 + ((yy - cy) / 140) ** 2 <= 1  # about 6% of the page
        arr[spot] = 255
        return Image.fromarray(arr.astype(np.uint8))
    if condition == "too_blurry":
        return img.filter(ImageFilter.GaussianBlur(9))
    if condition == "too_dark":
        return Image.fromarray((np.asarray(img, dtype=np.float32) * 0.12).astype(np.uint8))
    return img


def main() -> int:
    rng = random.Random(2026)  # noqa: S311 (reproducible synthetic data)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    labels = []
    k = 0
    for i in range(len(PEOPLE)):
        types = DOC_TYPES + ([EXTRA[i]] if i in EXTRA else [])
        for dtype in types:
            condition = CONDITIONS[k % len(CONDITIONS)]
            marathi = MARATHI_TITLES.get(dtype) if k % 3 == 0 else None
            title, lines, truth = document(dtype, i, rng)
            doc_id = f"d{k:03d}_{dtype}"
            apply(draw(title, lines, marathi), condition, rng).save(
                OUT / f"{doc_id}.jpg", quality=82
            )
            labels.append(
                {
                    "id": doc_id,
                    "file": f"{doc_id}.jpg",
                    "doc_type": dtype,
                    "condition": condition,
                    "marathi_title": bool(marathi),
                    "person": i,
                    "expect_reject": False,
                    "fields": truth,
                }
            )
            k += 1
    for condition in ("too_blurry", "too_dark"):
        title, lines, truth = document("income_certificate", 0, rng)
        doc_id = f"d{k:03d}_reject_{condition}"
        apply(draw(title, lines, None), condition, rng).save(OUT / f"{doc_id}.jpg", quality=82)
        labels.append(
            {
                "id": doc_id,
                "file": f"{doc_id}.jpg",
                "doc_type": "income_certificate",
                "condition": condition,
                "marathi_title": False,
                "person": 0,
                "expect_reject": True,
                "fields": truth,
            }
        )
        k += 1
    with (OUT / "labels.jsonl").open("w", encoding="utf-8") as fh:
        for row in labels:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Wrote {len(labels)} synthetic documents to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
