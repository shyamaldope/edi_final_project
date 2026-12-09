"""Shared test setup.

Tests build the schema with our real Alembic migrations, on:
  * PostgreSQL when TEST_DATABASE_URL is set (Docker Compose and CI do this),
  * otherwise a temporary SQLite file (local mode, no Docker needed).
Everything else is offline: LLM_PROVIDER=mock, no API keys, no network.
"""

import os
import tempfile

# These must be set before the app is imported, because settings are read at import.
_TMP = tempfile.mkdtemp(prefix="edi-tests-")
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", f"sqlite:///{_TMP}/test.db".replace("\\", "/")
)
os.environ.setdefault("REDIS_URL", "")  # empty = jobs run in-process
os.environ["STORAGE_DIR"] = f"{_TMP}/storage"
os.environ["LLM_PROVIDER"] = "mock"
# Rule 7: no network in tests, even if backend/.env turns Gemini on for the app. The opt-in
# REAL tests (RUN_REAL_GEMINI=1, tests/test_gemini.py) switch it on themselves.
os.environ["DOC_AI_PROVIDER"] = "local"
os.environ["INCLUDE_SYNTHETIC_SCHEMES"] = "true"  # tests use the synthetic fixtures
os.environ["EMBEDDING_PROVIDER"] = "mock"
os.environ["NOTIFIER"] = "console"
os.environ["LOGIN_RATE_LIMIT"] = "1000/minute"

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import get_engine, get_sessionmaker  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Role, User  # noqa: E402

TEST_PASSWORD = "Test-Password-123"
BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> Iterator[None]:
    """Start every test run from an empty schema, built by our Alembic migrations."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["database_url"] = get_settings().database_url
    cfg.attributes["skip_logging"] = True
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    """Each test starts with empty tables and a fresh rate-limit counter."""
    yield
    # Delete rows child-tables-first so foreign keys are never violated.
    with get_engine().begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    limiter.reset()


@pytest.fixture
def db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def make_user(db: Session, role: Role, email: str | None = None) -> User:
    user = User(
        email=email or f"{role.value}@example.test",
        full_name=f"Test {role.value}",
        password_hash=hash_password(TEST_PASSWORD),
        role=role,
        preferred_language="en",
    )
    db.add(user)
    db.commit()
    return user


def login(client: TestClient, email: str, password: str = TEST_PASSWORD) -> str:
    """Log in and return the access token."""
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["access_token"]
    return token


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
