"""Seed synthetic demo data.

Run:  make seed   (Docker)   or   .\\scripts\\local.ps1 seed   (local mode)

  * one demo user per role (SPEC §1),
  * the 8 SYNTHETIC demo schemes, published,
  * the gold scheme skeletons, as `needs_review` (they contain TODO_VERIFY_FROM_GR,
    so they cannot be published until a person fills them in from the GR),
  * a synthetic college with 200 synthetic students (documents as extracted values,
    consents, readiness snapshots) for the institute dashboard; the demo student
    and the institute admin are members.

All data is synthetic. The password comes from SEED_DEMO_PASSWORD (.env).
Safe to run many times: existing users and schemes are left as they are.
"""

import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.core.security import hash_password
from app.institutions.seed import seed_college
from app.models import InstitutionMember, Role, Scheme, User
from app.schemes.catalog import GOLD_DIR, SYNTHETIC_DIR, load_scheme_files
from app.schemes.real_catalogue import load_real_schemes
from app.schemes.versioning import create_version, publish

DEMO_USERS = [
    ("student@demo.test", "Priya Sunil Patil (demo)", Role.STUDENT, "mr"),
    ("institute@demo.test", "Demo College Scholarship Cell", Role.INSTITUTE_ADMIN, "en"),
    ("operator@demo.test", "Demo CSC Operator", Role.OPERATOR, "mr"),
    ("reviewer@demo.test", "Demo Scheme Reviewer", Role.REVIEWER, "en"),
    ("admin@demo.test", "Demo Super Admin", Role.SUPER_ADMIN, "en"),
]


def seed_users(session: Session, password: str) -> int:
    created = 0
    for email, name, role, lang in DEMO_USERS:
        if session.scalar(select(User).where(User.email == email)):
            continue
        session.add(
            User(
                email=email,
                full_name=name,
                password_hash=hash_password(password),
                role=role,
                preferred_language=lang,
            )
        )
        created += 1
    session.flush()
    return created


def seed_schemes(session: Session) -> tuple[int, int]:
    published = drafts = 0
    for dsl in load_scheme_files(SYNTHETIC_DIR):
        if session.scalar(select(Scheme).where(Scheme.scheme_id == dsl.scheme_id)):
            continue
        row = create_version(session, dsl, status="approved", notes="seed: synthetic demo")
        publish(session, row, reviewer_id=None, reviewer_name="seed (synthetic demo data)")
        published += 1
    for dsl in load_scheme_files(GOLD_DIR):
        if session.scalar(select(Scheme).where(Scheme.scheme_id == dsl.scheme_id)):
            continue
        create_version(session, dsl, status="needs_review", notes="seed: gold skeleton")
        drafts += 1
    return published, drafts


def main() -> int:
    password = os.environ.get("SEED_DEMO_PASSWORD")
    if not password:
        print("SEED_DEMO_PASSWORD is not set (copy .env.example to .env)", file=sys.stderr)
        return 1
    session = get_sessionmaker()()
    try:
        users = seed_users(session, password)
        published, drafts = seed_schemes(session)
        real = load_real_schemes(session)
        session.commit()
        # Phase 8: synthetic college with 200 students (documents + readiness snapshots)
        college = seed_college(session, hash_password(password), n=200)
        priya = session.scalar(select(User).where(User.email == "student@demo.test"))
        joined = session.scalar(
            select(InstitutionMember).where(
                InstitutionMember.institution_id == college.id,
                InstitutionMember.user_id == (priya.id if priya else -1),
            )
        )
        if priya is not None and joined is None:
            session.add(
                InstitutionMember(
                    institution_id=college.id,
                    user_id=priya.id,
                    member_role="student",
                    course_stream="engineering",
                    course_year=2,
                    category="OBC",
                    district="Pune",
                )
            )
        session.commit()
    finally:
        session.close()
    print(
        f"Users created: {users}. Synthetic schemes published (hidden from students): {published}."
    )
    print(f"Real schemes published: {len(real.published)}, unchanged: {len(real.unchanged)}.")
    print(f"Gold skeletons added for review: {drafts}.")
    print("Demo college: 200 synthetic students (student001..200@demo-college.test).")
    for email, _, role, _ in DEMO_USERS:
        print(f"  {role.value:<16} {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
