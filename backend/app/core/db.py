"""Database engine and session.

We use synchronous SQLAlchemy 2: simpler to read and explain than async, and FastAPI
runs sync endpoints in a thread pool, which is fine at our scale.

The main database is PostgreSQL (+ pgvector). For "local mode" without Docker the
same models also run on SQLite; code that needs a PostgreSQL-only feature checks
`is_postgres()` and uses a plain-Python fallback otherwise.
"""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # Make sure the folder for the SQLite file exists.
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn: Any, _record: Any) -> None:
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    return _make_engine(get_settings().database_url)


def is_postgres() -> bool:
    return get_engine().dialect.name == "postgresql"


def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
