"""Seed synthetic demo users: one per role (SPEC §1).

Run:  make seed     (inside the api container: python /scripts/seed_demo.py)

All accounts are synthetic. The password comes from SEED_DEMO_PASSWORD (.env).
Safe to run many times: existing users are left as they are.
Gold schemes and synthetic documents are added to this script in later phases.
"""

import os
import sys

from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.security import hash_password
from app.models import Role, User

DEMO_USERS = [
    ("student@demo.test", "Priya Sunil Patil (demo)", Role.STUDENT, "mr"),
    ("institute@demo.test", "Demo College Scholarship Cell", Role.INSTITUTE_ADMIN, "en"),
    ("operator@demo.test", "Demo CSC Operator", Role.OPERATOR, "mr"),
    ("reviewer@demo.test", "Demo Scheme Reviewer", Role.REVIEWER, "en"),
    ("admin@demo.test", "Demo Super Admin", Role.SUPER_ADMIN, "en"),
]


def main() -> int:
    password = os.environ.get("SEED_DEMO_PASSWORD")
    if not password:
        print("SEED_DEMO_PASSWORD is not set (copy .env.example to .env)", file=sys.stderr)
        return 1
    session = get_sessionmaker()()
    created = 0
    try:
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
        session.commit()
    finally:
        session.close()
    existing = len(DEMO_USERS) - created
    print(f"Seed done: {created} demo user(s) created, {existing} already existed.")
    for email, _, role, _ in DEMO_USERS:
        print(f"  {role.value:<16} {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
