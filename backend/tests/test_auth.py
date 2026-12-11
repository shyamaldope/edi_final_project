"""Auth flow: register, login, refresh, logout, me, token expiry, rate limit."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_token, encode_token
from app.models import AuditLog, Role, User
from tests.conftest import TEST_PASSWORD, auth_header, login, make_user


def test_register_creates_student(client: TestClient, db: Session) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "email": "New.Student@Example.test",
            "password": "long-enough-pw",
            "full_name": "Asha Pawar",
            "preferred_language": "mr",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "student"
    assert body["email"] == "new.student@example.test"  # stored lower-case
    assert "password" not in str(body)
    user = db.scalar(select(User).where(User.email == "new.student@example.test"))
    assert user is not None and user.password_hash.startswith("$argon2")


def test_register_cannot_choose_role(client: TestClient) -> None:
    """Role manipulation in self-registration is rejected (422)."""
    response = client.post(
        "/api/auth/register",
        json={
            "email": "x@example.test",
            "password": "long-enough-pw",
            "full_name": "X",
            "role": "super_admin",
        },
    )
    assert response.status_code == 422


def test_register_duplicate_email(client: TestClient, db: Session) -> None:
    make_user(db, Role.STUDENT, "dup@example.test")
    response = client.post(
        "/api/auth/register",
        json={"email": "dup@example.test", "password": "long-enough-pw", "full_name": "D"},
    )
    assert response.status_code == 409


def test_register_rejects_short_password(client: TestClient) -> None:
    response = client.post(
        "/api/auth/register",
        json={"email": "s@example.test", "password": "short", "full_name": "S"},
    )
    assert response.status_code == 422


def test_login_success_sets_httponly_refresh_cookie(client: TestClient, db: Session) -> None:
    make_user(db, Role.STUDENT)
    response = client.post(
        "/api/auth/login", json={"email": "student@example.test", "password": TEST_PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "student"
    cookie_header = response.headers["set-cookie"]
    assert "refresh_token=" in cookie_header
    assert "HttpOnly" in cookie_header
    assert "Path=/api/auth" in cookie_header


@pytest.mark.parametrize(
    ("email", "password"),
    [("student@example.test", "wrong-password"), ("nobody@example.test", TEST_PASSWORD)],
)
def test_login_failure_same_message(
    client: TestClient, db: Session, email: str, password: str
) -> None:
    make_user(db, Role.STUDENT)
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


def test_login_is_audited(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    login(client, user.email)
    client.post("/api/auth/login", json={"email": user.email, "password": "bad-password"})
    actions = [a.action for a in db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert actions == ["auth.login", "auth.login_failed"]


def test_me_requires_token(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401


def test_me_returns_user(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.INSTITUTE_ADMIN)
    token = login(client, user.email)
    response = client.get("/api/auth/me", headers=auth_header(token))
    assert response.status_code == 200
    assert response.json()["role"] == "institute_admin"


def test_retired_reviewer_role_cannot_sign_in_or_be_created(
    client: TestClient, db: Session
) -> None:
    """Scheme review moved into the Admin workspace: the reviewer login is retired."""
    make_user(db, Role.REVIEWER, "old-reviewer@example.test")
    refused = client.post(
        "/api/auth/login",
        json={"email": "old-reviewer@example.test", "password": TEST_PASSWORD},
    )
    assert refused.status_code == 403 and refused.json()["detail"] == "role_retired"
    # An access token issued before the change stops working too.
    old = db.scalar(select(User).where(User.email == "old-reviewer@example.test"))
    assert old is not None
    stale = encode_token(create_token(old.id, old.role.value, "access"))
    assert client.get("/api/auth/me", headers=auth_header(stale)).status_code == 403
    assert client.get("/api/review/tasks", headers=auth_header(stale)).status_code == 403
    # The super admin cannot create new reviewer accounts.
    admin = auth_header(login(client, make_user(db, Role.SUPER_ADMIN).email))
    created = client.post(
        "/api/admin/users",
        headers=admin,
        json={
            "email": "new-reviewer@example.test",
            "password": "long-enough-pw",
            "full_name": "New Reviewer",
            "role": "reviewer",
        },
    )
    assert created.status_code == 422
    # Review itself is open to the super admin.
    assert client.get("/api/review/tasks", headers=admin).status_code == 200


def test_expired_access_token_rejected(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": str(user.id),
            "role": "student",
            "type": "access",
            "jti": "x",
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/auth/me", headers=auth_header(expired)).status_code == 401


def test_token_with_wrong_secret_rejected(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    forged = jwt.encode(
        {
            "sub": str(user.id),
            "role": "super_admin",
            "type": "access",
            "jti": "x",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "attacker-secret-that-is-long-enough-xx",
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers=auth_header(forged)).status_code == 401


def test_refresh_token_cannot_be_used_as_access_token(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    login(client, user.email)
    refresh_cookie = client.cookies.get("refresh_token")
    assert refresh_cookie
    assert client.get("/api/auth/me", headers=auth_header(refresh_cookie)).status_code == 401


def test_refresh_rotates_token(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    login(client, user.email)
    old_cookie = client.cookies.get("refresh_token")

    response = client.post("/api/auth/refresh")
    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert client.get("/api/auth/me", headers=auth_header(new_token)).status_code == 200

    # The old refresh token was revoked by rotation and cannot be reused.
    client.cookies.clear()
    client.cookies.set("refresh_token", old_cookie, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_without_cookie(client: TestClient) -> None:
    assert client.post("/api/auth/refresh").status_code == 401


def test_logout_revokes_refresh_token(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    login(client, user.email)
    cookie = client.cookies.get("refresh_token")
    assert client.post("/api/auth/logout").status_code == 204

    client.cookies.set("refresh_token", cookie, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_inactive_user_cannot_login(client: TestClient, db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    user.is_active = False
    db.commit()
    response = client.post("/api/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 401


def test_login_rate_limit(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOGIN_RATE_LIMIT", "3/minute")
    get_settings.cache_clear()
    try:
        make_user(db, Role.STUDENT)
        payload = {"email": "student@example.test", "password": "wrong-password"}
        codes = [client.post("/api/auth/login", json=payload).status_code for _ in range(4)]
        assert codes == [401, 401, 401, 429]
    finally:
        monkeypatch.delenv("LOGIN_RATE_LIMIT")
        get_settings.cache_clear()
