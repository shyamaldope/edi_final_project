"""Phase 3: review queue, per-rule decisions, publish, rollback, change diff (API)."""

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, ReviewTask, Role
from app.schemes.catalog import DATA_DIR
from tests.conftest import auth_header, login, make_user

PDF = DATA_DIR / "synthetic_grs" / "pdf" / "gr_syn_hostel_allowance.pdf"


def reviewer(client: TestClient, db: Session) -> dict[str, str]:
    make_user(db, Role.SUPER_ADMIN, "reviewer@example.test")  # review is an Admin task
    return auth_header(login(client, "reviewer@example.test"))


def ingest(
    client: TestClient, headers: dict[str, str], data: bytes | None = None, name: str = "gr.pdf"
) -> dict[str, Any]:
    body = data if data is not None else PDF.read_bytes()
    mime = "application/pdf" if body.startswith(b"%PDF") else "text/plain"
    response = client.post(
        "/api/ingest/upload",
        headers=headers,
        files={"file": (name, body, mime)},
        data={
            "scheme_id": "syn_hostel_allowance",
            "title": "Hostel (SYNTHETIC)",
            "synthetic": "true",
        },
    )
    assert response.status_code == 201 and response.json()["status"] == "done", response.text
    job: dict[str, Any] = response.json()
    return job


def only_task(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    tasks = client.get("/api/review/tasks", params={"status_filter": "open"}, headers=headers)
    assert tasks.status_code == 200 and len(tasks.json()) == 1
    detail = client.get(f"/api/review/tasks/{tasks.json()[0]['id']}", headers=headers)
    task: dict[str, Any] = detail.json()
    return task


def rule_ids(node: dict[str, Any]) -> list[str]:
    if "field" in node:
        return [node["id"]]
    kids = node.get("all", []) + node.get("any", []) + ([node["not"]] if "not" in node else [])
    return [r for k in kids for r in rule_ids(k)]


def approve_all(
    client: TestClient, headers: dict[str, str], task: dict[str, Any], **extra: Any
) -> Any:
    decisions = {r: "approve" for r in rule_ids(task["dsl"]["criteria"])}
    body = {"decisions": decisions, "benefit_amount": 10000, "benefit_verified": True, **extra}
    return client.post(f"/api/review/tasks/{task['id']}/decide", headers=headers, json=body)


def test_ingest_opens_task_with_validation_and_highlighted_page(
    client: TestClient, db: Session
) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    task = only_task(client, headers)
    assert task["status"] == "open" and task["synthetic"] is True
    assert task["errors"] == 0 and task["confidence"] == 1.0
    assert task["diff"]["first_version"] is True and len(task["diff"]["added"]) == 4
    assert set(task["validation"]["layers_run"]) >= {"grounding", "consistency", "boundary"}
    page = client.get(f"/api/review/tasks/{task['id']}/pages/2", headers=headers)
    assert page.status_code == 200 and page.content.startswith(b"\x89PNG")
    assert client.get(f"/api/review/tasks/{task['id']}/pages/9", headers=headers).status_code == 404


def test_approve_then_publish_makes_scheme_visible(client: TestClient, db: Session) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    task = only_task(client, headers)
    early = client.post(f"/api/review/tasks/{task['id']}/publish", headers=headers)
    assert early.status_code == 422  # must be approved first

    partial = client.post(
        f"/api/review/tasks/{task['id']}/decide",
        headers=headers,
        json={"decisions": {"r1": "approve"}},
    )
    assert partial.status_code == 422 and "decide every rule" in partial.text

    approved = approve_all(client, headers, task)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    published = client.post(f"/api/review/tasks/{task['id']}/publish", headers=headers)
    assert published.status_code == 200 and published.json()["status"] == "published"

    listed = client.get("/api/schemes").json()
    assert [s["scheme_id"] for s in listed] == ["syn_hostel_allowance"]
    live = client.get("/api/schemes/syn_hostel_allowance").json()
    assert live["benefit"] == {
        "description": live["benefit"]["description"],
        "amount": 10000,
        "amount_verified": True,
    }
    assert live["reviewed_by"] == "Test super_admin"
    actions = {a.action for a in db.scalars(select(AuditLog))}
    assert {"review.approve", "scheme.publish"} <= actions


def test_rejected_rule_is_removed_and_bad_edit_is_blocked(client: TestClient, db: Session) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    task = only_task(client, headers)
    # Editing a number so it no longer matches its GR quote is refused (rule 4).
    bad = approve_all(client, headers, task, edits={"r2": {"value": 650000}})
    assert bad.status_code == 422 and "grounding" in bad.text

    decisions = {r: "approve" for r in rule_ids(task["dsl"]["criteria"])} | {"r1": "reject"}
    ok = client.post(
        f"/api/review/tasks/{task['id']}/decide",
        headers=headers,
        json={"decisions": decisions, "benefit_amount": None},
    )
    assert ok.status_code == 200, ok.text
    stored = db.get(ReviewTask, task["id"])
    assert stored is not None and stored.approved_version_id is not None
    from app.models import SchemeVersion  # noqa: PLC0415

    version = db.get(SchemeVersion, stored.approved_version_id)
    assert version is not None and "r1" not in rule_ids(version.dsl["criteria"])
    assert version.dsl["benefit"]["amount"] is None


def test_changed_gr_produces_diff_and_rollback_works(client: TestClient, db: Session) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    first = only_task(client, headers)
    approve_all(client, headers, first)
    client.post(f"/api/review/tasks/{first['id']}/publish", headers=headers)

    gr = json.loads(
        (DATA_DIR / "synthetic_grs" / "gr_syn_hostel_allowance.json").read_text("utf-8")
    )
    text = "\f".join("\n".join(page) for page in gr["pages"]).replace("6,00,000", "7,00,000")
    ingest(client, headers, text.encode(), name="gr_changed.txt")
    second = only_task(client, headers)
    assert second["has_changes"] is True
    changed = second["diff"]["changed"]
    assert [(c["field"], c["old"]["value"], c["new"]["value"]) for c in changed] == [
        ("annual_family_income", 600000, 700000)
    ]

    approve_all(client, headers, second)
    client.post(f"/api/review/tasks/{second['id']}/publish", headers=headers)
    live = client.get("/api/schemes/syn_hostel_allowance").json()
    assert live["version"] == 4  # v1 draft, v2 approved, v3 draft, v4 approved
    versions = client.get("/api/admin/schemes/syn_hostel_allowance/versions", headers=headers)
    statuses = [v["status"] for v in versions.json()]
    assert statuses == ["published", "archived", "archived", "archived"]

    back = client.post(
        "/api/admin/schemes/syn_hostel_allowance/rollback", headers=headers, json={"version": 2}
    )
    assert back.status_code == 200 and back.json()["version"] == 5
    assert client.get("/api/schemes/syn_hostel_allowance").json()["version"] == 5
    income = client.get("/api/schemes/syn_hostel_allowance").json()["criteria"]["all"][1]
    assert income["value"] == 600000


def test_reject_task_and_role_guard(client: TestClient, db: Session) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    task = only_task(client, headers)
    rejected = client.post(
        f"/api/review/tasks/{task['id']}/reject", headers=headers, json={"comment": "wrong GR"}
    )
    assert rejected.json()["status"] == "rejected" and rejected.json()["comment"] == "wrong GR"
    assert (
        client.post(f"/api/review/tasks/{task['id']}/reject", headers=headers, json={}).status_code
        == 422
    )

    make_user(db, Role.STUDENT)
    student = auth_header(login(client, "student@example.test"))
    assert client.get("/api/review/tasks", headers=student).status_code == 403
    assert (
        client.post(
            "/api/admin/schemes/x/rollback", headers=student, json={"version": 1}
        ).status_code
        == 403
    )
