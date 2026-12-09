"""Super admin links a college-admin account to a college; only then can it open the dashboard."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from tests.conftest import auth_header, login, make_user


def test_create_college_link_admin_then_dashboard_opens(client: TestClient, db: Session) -> None:
    make_user(db, Role.SUPER_ADMIN, "root@example.test")
    college_admin = make_user(db, Role.INSTITUTE_ADMIN, "cell@example.test")
    student = make_user(db, Role.STUDENT, "s@example.test")
    db.commit()
    root = auth_header(login(client, "root@example.test"))
    cell = auth_header(login(client, "cell@example.test"))

    # not linked yet: no college, dashboard refused
    assert client.get("/api/institute/institutions", headers=cell).json() == []
    assert client.get("/api/institute/dashboard", headers=cell).status_code == 404

    bad = client.post("/api/admin/institutions", json={"name": "X", "code": "lower"}, headers=root)
    assert bad.status_code == 422
    made = client.post(
        "/api/admin/institutions",
        json={"name": "Test College", "code": "TC01", "district": "Pune"},
        headers=root,
    )
    assert made.status_code == 201
    inst_id = made.json()["id"]
    dup = client.post(
        "/api/admin/institutions", json={"name": "Again", "code": "TC01"}, headers=root
    )
    assert dup.status_code == 409

    # only a college-admin account can be linked
    wrong = client.post(
        f"/api/admin/institutions/{inst_id}/admins", json={"user_id": student.id}, headers=root
    )
    assert wrong.status_code == 422
    linked = client.post(
        f"/api/admin/institutions/{inst_id}/admins",
        json={"user_id": college_admin.id},
        headers=root,
    )
    assert linked.status_code == 200
    assert [a["email"] for a in linked.json()["admins"]] == ["cell@example.test"]

    assert [i["id"] for i in client.get("/api/institute/institutions", headers=cell).json()] == [
        inst_id
    ]
    board = client.get("/api/institute/dashboard", headers=cell)
    assert board.status_code == 200 and board.json()["total"] == 0

    # one college per admin
    other = client.post(
        "/api/admin/institutions", json={"name": "Other", "code": "OT01"}, headers=root
    )
    clash = client.post(
        f"/api/admin/institutions/{other.json()['id']}/admins",
        json={"user_id": college_admin.id},
        headers=root,
    )
    assert clash.status_code == 409

    # unlink -> access gone again
    gone = client.delete(
        f"/api/admin/institutions/{inst_id}/admins/{college_admin.id}", headers=root
    )
    assert gone.status_code == 200 and gone.json()["admins"] == []
    assert client.get("/api/institute/dashboard", headers=cell).status_code == 404

    # only the super admin may do any of this
    assert client.get("/api/admin/institutions", headers=cell).status_code == 403
    assert (
        client.post(
            "/api/admin/institutions", json={"name": "Mine", "code": "MY01"}, headers=cell
        ).status_code
        == 403
    )
