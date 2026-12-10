"""Scheme catalog and eligibility preview over HTTP."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from app.schemes.catalog import GOLD_DIR, SYNTHETIC_DIR, load_scheme_files
from app.schemes.versioning import create_version, publish
from tests.conftest import auth_header, login, make_user


def seed_schemes(db: Session) -> None:
    for s in load_scheme_files(SYNTHETIC_DIR):
        publish(db, create_version(db, s), None, "test")
    for s in load_scheme_files(GOLD_DIR):
        create_version(db, s)
    db.commit()


def test_only_published_schemes_listed(client: TestClient, db: Session) -> None:
    seed_schemes(db)
    ids = {s["scheme_id"] for s in client.get("/api/schemes").json()}
    assert len(ids) == 8
    assert all(i.startswith("syn_") for i in ids)  # gold skeletons are not published


def test_get_scheme_and_404(client: TestClient, db: Session) -> None:
    seed_schemes(db)
    assert client.get("/api/schemes/syn_hostel_allowance").json()["synthetic"] is True
    assert client.get("/api/schemes/gold_postmatric_sc").status_code == 404


def test_preview_requires_login(client: TestClient) -> None:
    assert client.post("/api/eligibility/preview", json={}).status_code == 401


def test_preview_returns_result_per_scheme(client: TestClient, db: Session) -> None:
    seed_schemes(db)
    token = login(client, make_user(db, Role.STUDENT).email)
    body = {
        "values": {
            "gender": "female",
            "course_stream": "engineering",
            "previous_marks_percentage": 82,
            "annual_family_income": 180000,
            "domicile_state": "MH",
            "category": "SC",
            "course_level": "ug",
            "course_year": 1,
            "admission_type": "cap",
        },
        "documents": [
            {"document_id": "d1", "type": "income_certificate", "financial_year": "2023-24"}
        ],
        "as_of": "2026-12-06",
    }
    results = client.post("/api/eligibility/preview", json=body, headers=auth_header(token)).json()
    by_id = {r["scheme_id"]: r for r in results}
    assert len(by_id) == 8
    # Criteria pass, but the income certificate is from the wrong FY and others are missing.
    assert by_id["syn_women_engineering_merit"]["status"] == "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    assert by_id["syn_obc_tuition_support"]["status"] == "NOT_ELIGIBLE"
    assert by_id["syn_disability_support"]["status"] == "CANNOT_DECIDE"
    assert by_id["syn_first_year_merit"]["unmapped_conditions"][0]["text"].startswith(
        "The student must not"
    )


def test_todo_report_for_reviewers(client: TestClient, db: Session) -> None:
    seed_schemes(db)
    student_token = login(client, make_user(db, Role.STUDENT).email)
    assert (
        client.get("/api/admin/todo-verify", headers=auth_header(student_token)).status_code == 403
    )
    token = login(client, make_user(db, Role.SUPER_ADMIN).email)
    report = client.get("/api/admin/todo-verify", headers=auth_header(token)).json()
    assert {r["scheme_id"] for r in report} == {"gold_postmatric_sc", "gold_shahu_maharaj_fee"}
