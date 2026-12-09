"""A throwaway in-memory database for the journey-v2 evaluations (J6).

The journey evaluations walk real service code (parse, confirm, plan, results), which
needs a database. They never touch local.db: each run builds an empty SQLite database
in memory, loads the published real schemes into it, and drops it at the end.
"""

from secrets import token_hex

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Role, User
from app.schemes.real_catalogue import load_real_schemes


def scratch_db(with_real_schemes: bool = True) -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(engine)()
    if with_real_schemes:
        load_real_schemes(db)
        db.commit()
    return db


def new_student(db: Session, name: str) -> User:
    """A synthetic student account (random password hash: nobody can log in)."""
    user = User(
        email=f"{name}@eval.example.test",
        full_name=f"Eval {name}",
        password_hash=token_hex(16),
        role=Role.STUDENT,
        preferred_language="en",
    )
    db.add(user)
    db.commit()
    return user
