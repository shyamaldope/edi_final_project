"""Synthetic demo college with N students (SPEC F14 AC: 200 students, < 2 s).

Every student gets real `documents` + `extracted_fields` rows with made-up values
(no files), as if their uploads had been read, so the dashboard numbers come from
the real pipeline: consistency checker -> rule engine -> roadmap -> snapshot.
The mix is random but fixed (seeded): some students have an old income
certificate, a missing caste validity certificate, a name spelled differently, or
have not started at all. All names are invented; nothing here is a real person.
"""

import hashlib
import random
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.institutions.readiness import refresh_snapshot
from app.models import (
    Consent,
    Document,
    ExtractedField,
    Institution,
    InstitutionMember,
    NotificationPref,
    Role,
    User,
)
from app.rules.profile import financial_year_of, previous_financial_year

FIRST = [
    "Aarti",
    "Sneha",
    "Pooja",
    "Komal",
    "Rutuja",
    "Sakshi",
    "Neha",
    "Priyanka",
    "Amit",
    "Rohan",
    "Sagar",
    "Akash",
    "Omkar",
    "Vishal",
    "Pratik",
    "Tejas",
    "Shubham",
    "Kiran",
]
LAST = [
    "Patil",
    "Pawar",
    "Shinde",
    "Jadhav",
    "Kale",
    "More",
    "Gaikwad",
    "Deshmukh",
    "Kadam",
    "Chavan",
    "Bhosale",
    "Salunkhe",
    "Mane",
    "Thorat",
    "Waghmare",
    "Kamble",
]
FATHER = ["Sunil", "Ramesh", "Suresh", "Ganesh", "Vijay", "Anil", "Prakash", "Dilip"]
DISTRICTS = ["Pune", "Nashik", "Satara", "Kolhapur", "Ahmednagar", "Solapur"]
CATEGORIES = ["OBC", "OBC", "OBC", "SC", "ST", "VJNT", "OPEN", "EWS", "SBC"]
STREAMS = ["engineering", "engineering", "engineering", "pharmacy", "science"]
FEMALE = {"Aarti", "Sneha", "Pooja", "Komal", "Rutuja", "Sakshi", "Neha", "Priyanka", "Kiran"}
COLLEGE_CODE = "DEMO-COE"


def _doc(user_id: int, doc_type: str, fields: dict[str, object]) -> Document:
    fake = f"synthetic:{user_id}:{doc_type}".encode()
    doc = Document(
        user_id=user_id,
        status="ready",
        doc_type=doc_type,
        type_confidence=0.95,
        type_method="keywords",
        source="upload",
        trust="medium",
        filename=f"{doc_type}_synthetic.jpg",
        mime="image/jpeg",
        size_bytes=len(fake),
        sha256=hashlib.sha256(fake).hexdigest(),
        storage_path=None,  # seeded: no file, only the values
        page_count=1,
        extract_method="regex",
        confirmed=True,
    )
    for name, value in fields.items():
        doc.fields.append(
            ExtractedField(
                name=name,
                value=value,
                raw_text=str(value),
                confidence=0.9,
                page=1,
                bbox=None,
                method="regex",
            )
        )
    return doc


def seed_college(
    db: Session, password_hash: str, n: int = 200, today: date | None = None, seed: int = 7
) -> Institution:
    """Create the demo college (once) with `n` synthetic students and their snapshots."""
    today = today or date.today()
    found = db.scalar(select(Institution).where(Institution.code == COLLEGE_CODE))
    if found is not None:
        return found
    rng = random.Random(seed)  # noqa: S311 (repeatable demo data, not security)
    college = Institution(
        name="Demo College of Engineering (SYNTHETIC)",
        code=COLLEGE_CODE,
        district="Pune",
        synthetic=True,
    )
    db.add(college)
    db.flush()
    admin = db.scalar(select(User).where(User.email == "institute@demo.test"))
    if admin is not None:
        db.add(InstitutionMember(institution_id=college.id, user_id=admin.id, member_role="admin"))
    fy, old_fy = (
        financial_year_of(today),
        previous_financial_year(previous_financial_year(financial_year_of(today))),
    )
    for i in range(1, n + 1):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        father = rng.choice(FATHER)
        name = f"{first} {father} {last}"
        category = rng.choice(CATEGORIES)
        district = rng.choice(DISTRICTS)
        stream = rng.choice(STREAMS)
        year = rng.randint(1, 4)
        user = User(
            email=f"student{i:03d}@demo-college.test",
            full_name=f"{name} (synthetic)",
            password_hash=password_hash,
            role=Role.STUDENT,
            preferred_language=rng.choice(["mr", "mr", "en", "hi"]),
        )
        db.add(user)
        db.flush()
        db.add(
            InstitutionMember(
                institution_id=college.id,
                user_id=user.id,
                member_role="student",
                course_stream=stream,
                course_year=year,
                category=category,
                district=district,
            )
        )
        db.add(Consent(user_id=user.id, purpose="check", granted=True))
        if rng.random() < 0.95:  # a few students do not share with the college
            db.add(Consent(user_id=user.id, purpose="share_institute", granted=True))
        if rng.random() < 0.6:
            db.add(Consent(user_id=user.id, purpose="notifications", granted=True))
            db.add(NotificationPref(user_id=user.id, kind="institute"))
        if rng.random() < 0.12:
            continue  # not started: no documents yet
        dob = date(today.year - rng.randint(18, 23), rng.randint(1, 12), rng.randint(1, 28))
        gender = "female" if first in FEMALE else "male"
        income = rng.choice([120000, 180000, 240000, 300000, 450000, 650000, 950000])
        printed = name if rng.random() > 0.08 else f"{last} {first}"  # some name-order variants
        docs = [
            _doc(
                user.id,
                "aadhaar",
                {
                    "name": name,
                    "date_of_birth": dob.isoformat(),
                    "gender": gender,
                    "aadhaar_last4": f"{rng.randint(0, 9999):04d}",
                },
            ),
            _doc(
                user.id,
                "income_certificate",
                {
                    "name": printed,
                    "father_name": father,
                    "district": district,
                    "annual_family_income": income,
                    "financial_year": fy if rng.random() > 0.3 else old_fy,
                },
            ),
            _doc(
                user.id,
                "admission_letter",
                {
                    "name": name,
                    "course_level": "ug",
                    "course_stream": stream,
                    "course_year": year,
                    "admission_type": "cap" if rng.random() > 0.1 else "management",
                },
            ),
        ]
        if category not in ("OPEN", "EWS"):
            docs.append(
                _doc(
                    user.id,
                    "caste_certificate",
                    {"name": name, "category": category, "district": district},
                )
            )
            if rng.random() < 0.6:
                docs.append(
                    _doc(
                        user.id, "caste_validity_certificate", {"name": name, "category": category}
                    )
                )
        if rng.random() < 0.7:
            docs.append(
                _doc(
                    user.id,
                    "domicile_certificate",
                    {"name": name, "domicile_state": "MH", "district": district},
                )
            )
        if rng.random() < 0.6:
            docs.append(
                _doc(
                    user.id,
                    "marksheet",
                    {"name": name, "previous_marks_percentage": rng.randint(45, 95)},
                )
            )
        db.add_all(docs)
    db.flush()
    members = db.scalars(
        select(InstitutionMember.user_id).where(
            InstitutionMember.institution_id == college.id,
            InstitutionMember.member_role == "student",
        )
    ).all()
    for user_id in members:
        refresh_snapshot(db, user_id, today)
    db.flush()
    return college
