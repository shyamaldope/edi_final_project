"""Role-based access: every role can log in, and each area allows only the right roles."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Role
from tests.conftest import auth_header, login, make_user

# area -> roles that may open it. Must match app/api/areas.py.
ALLOWED = {
    "student": {Role.STUDENT},
    "institute": {Role.INSTITUTE_ADMIN, Role.SUPER_ADMIN},
    "operator": {Role.OPERATOR, Role.SUPER_ADMIN},
    "admin": {Role.SUPER_ADMIN},
}

# The scheme-reviewer login is retired (review is part of Admin); see test_auth.py.
ACTIVE_ROLES = [role for role in Role if role != Role.REVIEWER]
MATRIX = [(role, area) for role in ACTIVE_ROLES for area in ALLOWED]


@pytest.mark.parametrize("role", ACTIVE_ROLES)
def test_every_role_can_log_in(client: TestClient, db: Session, role: Role) -> None:
    user = make_user(db, role)
    token = login(client, user.email)
    me = client.get("/api/auth/me", headers=auth_header(token)).json()
    assert me["role"] == role.value


@pytest.mark.parametrize(("role", "area"), MATRIX, ids=[f"{r.value}-{a}" for r, a in MATRIX])
def test_area_access_matrix(client: TestClient, db: Session, role: Role, area: str) -> None:
    user = make_user(db, role)
    token = login(client, user.email)
    response = client.get(f"/api/{area}/home", headers=auth_header(token))
    expected = 200 if role in ALLOWED[area] else 403
    assert response.status_code == expected, f"{role.value} -> {area}"


@pytest.mark.parametrize("area", list(ALLOWED))
def test_areas_require_login(client: TestClient, area: str) -> None:
    assert client.get(f"/api/{area}/home").status_code == 401


def test_student_cannot_create_users(client: TestClient, db: Session) -> None:
    student = make_user(db, Role.STUDENT)
    token = login(client, student.email)
    response = client.post(
        "/api/admin/users",
        headers=auth_header(token),
        json={
            "email": "evil@example.test",
            "password": "long-enough-pw",
            "full_name": "E",
            "role": "super_admin",
        },
    )
    assert response.status_code == 403


def test_super_admin_creates_operator(client: TestClient, db: Session) -> None:
    admin = make_user(db, Role.SUPER_ADMIN)
    token = login(client, admin.email)
    response = client.post(
        "/api/admin/users",
        headers=auth_header(token),
        json={
            "email": "rev@example.test",
            "password": "long-enough-pw",
            "full_name": "R",
            "role": "operator",
        },
    )
    assert response.status_code == 201
    assert response.json()["role"] == "operator"

    # The new operator can log in, and the action was audited.
    login(client, "rev@example.test", "long-enough-pw")
    actions = [a.action for a in db.scalars(select(AuditLog))]
    assert "admin.user_created" in actions

    listing = client.get("/api/admin/users", headers=auth_header(token))
    assert {u["email"] for u in listing.json()} == {admin.email, "rev@example.test"}
