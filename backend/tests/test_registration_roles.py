"""Workstream 2 tests: public registration, pending/approved/rejected institutes, and role RBAC."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Role
from tests.conftest import auth_header, login, make_user


def test_public_student_citizen_and_privilege_escalation_blocks(client: TestClient) -> None:
    # 1. Student public registration
    r_stud = client.post(
        "/api/auth/register",
        json={
            "email": "ws2_student@example.test",
            "password": "Password123!",
            "full_name": "WS2 Student",
            "account_type": "student",
        },
    )
    assert r_stud.status_code == 201
    assert r_stud.json()["role"] == "student"
    stud_tok = login(client, "ws2_student@example.test", "Password123!")
    assert client.get("/api/admin/users", headers=auth_header(stud_tok)).status_code == 403
    assert client.get("/api/operator/sessions", headers=auth_header(stud_tok)).status_code == 403
    assert client.get("/api/review/tasks", headers=auth_header(stud_tok)).status_code == 403

    # 2. Citizen public registration
    r_cit = client.post(
        "/api/auth/register",
        json={
            "email": "ws2_citizen@example.test",
            "password": "Password123!",
            "full_name": "WS2 Citizen",
            "account_type": "citizen",
        },
    )
    assert r_cit.status_code == 201
    assert r_cit.json()["role"] == "student"

    # 3. Privilege escalation attempts on public registration must be rejected (422)
    for bad_role in ("super_admin", "operator", "reviewer", "institute_admin"):
        bad = client.post(
            "/api/auth/register",
            json={
                "email": f"esc_{bad_role}@example.test",
                "password": "Password123!",
                "full_name": "Esc",
                "role": bad_role,
            },
        )
        assert bad.status_code == 422

    # 4. Privilege/status manipulation on institute registration rejected (422)
    bad_inst = client.post(
        "/api/auth/register-institute",
        json={
            "email": "esc_inst@example.test",
            "password": "Password123!",
            "full_name": "Esc Inst",
            "institute_name": "Test College",
            "institute_code": "ESC01",
            "district": "Pune",
            "address": "123 FC Road, Pune",
            "contact_phone": "+91 9876543210",
            "status": "approved",
        },
    )
    assert bad_inst.status_code == 422


def test_institute_pending_approval_rejection_and_admin_staff_creation(
    client: TestClient, db: Session
) -> None:
    make_user(db, Role.SUPER_ADMIN, "ws2_admin@example.test")
    admin_headers = auth_header(login(client, "ws2_admin@example.test"))

    # 1. Public Institute registration -> PENDING
    r_inst1 = client.post(
        "/api/auth/register-institute",
        json={
            "email": "inst_ok@example.test",
            "password": "Password123!",
            "full_name": "Principal One",
            "institute_name": "Pune Engineering College",
            "institute_code": "PEC_WS2",
            "district": "Pune",
            "address": "Shivajinagar, Pune",
            "contact_phone": "020-25501234",
            "registration_number": "AISHE-1001",
        },
    )
    assert r_inst1.status_code == 201
    inst1_id = r_inst1.json()["institution_id"]
    assert r_inst1.json()["institution_status"] == "pending"

    inst1_headers = auth_header(login(client, "inst_ok@example.test", "Password123!"))
    # Pending institute sees pending status, blocked from dashboard/analytics/export
    st1 = client.get("/api/institute/status", headers=inst1_headers)
    assert st1.status_code == 200 and st1.json()["status"] == "pending"
    assert client.get("/api/institute/dashboard", headers=inst1_headers).status_code == 403
    assert client.get("/api/institute/analytics", headers=inst1_headers).status_code == 403
    assert client.get("/api/institute/export.csv", headers=inst1_headers).status_code == 403

    # Non-admin cannot approve an institute
    assert (
        client.post(
            f"/api/admin/institutions/{inst1_id}/review",
            headers=inst1_headers,
            json={"decision": "approved"},
        ).status_code
        == 403
    )

    # 2. Admin approves institute -> dashboard accessible + audit logged
    rev1 = client.post(
        f"/api/admin/institutions/{inst1_id}/review",
        headers=admin_headers,
        json={"decision": "approved", "note": "Verified AISHE"},
    )
    assert rev1.status_code == 200
    assert rev1.json()["status"] == "approved"
    assert client.get("/api/institute/dashboard", headers=inst1_headers).status_code == 200

    # 3. Second institute registered and REJECTED -> stays blocked
    r_inst2 = client.post(
        "/api/auth/register-institute",
        json={
            "email": "inst_rej@example.test",
            "password": "Password123!",
            "full_name": "Principal Two",
            "institute_name": "Fake College",
            "institute_code": "FAKE_WS2",
            "district": "Pune",
            "address": "Unknown Street",
            "contact_phone": "9876543210",
        },
    )
    assert r_inst2.status_code == 201
    inst2_id = r_inst2.json()["institution_id"]
    rev2 = client.post(
        f"/api/admin/institutions/{inst2_id}/review",
        headers=admin_headers,
        json={"decision": "rejected", "note": "Invalid registration"},
    )
    assert rev2.status_code == 200
    assert rev2.json()["status"] == "rejected"
    inst2_headers = auth_header(login(client, "inst_rej@example.test", "Password123!"))
    assert client.get("/api/institute/status", headers=inst2_headers).json()["status"] == "rejected"
    assert client.get("/api/institute/dashboard", headers=inst2_headers).status_code == 403

    # 4. Operator and Admin creation via authorized Admin. The separate scheme-reviewer
    # login is retired (review happens in the Admin workspace), so it is refused.
    retired = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "ws2_rev@example.test",
            "password": "Password123!",
            "full_name": "Staff reviewer",
            "role": "reviewer",
        },
    )
    assert retired.status_code == 422
    for role_val, email in (
        ("operator", "ws2_op@example.test"),
        ("super_admin", "ws2_admin2@example.test"),
    ):
        cr = client.post(
            "/api/admin/users",
            headers=admin_headers,
            json={
                "email": email,
                "password": "Password123!",
                "full_name": f"Staff {role_val}",
                "role": role_val,
            },
        )
        assert cr.status_code == 201
        tok = login(client, email, "Password123!")
        assert client.get("/api/auth/me", headers=auth_header(tok)).json()["role"] == role_val

    op_h = auth_header(login(client, "ws2_op@example.test", "Password123!"))
    assert client.get("/api/operator/sessions", headers=op_h).status_code == 200
    assert client.get("/api/admin/users", headers=op_h).status_code == 403

    # Scheme review is part of Admin: the operator cannot open it, the admin can.
    assert client.get("/api/review/tasks", headers=op_h).status_code == 403
    assert client.get("/api/review/tasks", headers=admin_headers).status_code == 200

    # Audit log contains registration + approval + rejection + staff creation
    actions = {row.action for row in db.scalars(select(AuditLog)).all()}
    assert {
        "auth.register_institute",
        "admin.institution_approved",
        "admin.institution_rejected",
        "admin.user_created",
    } <= actions
