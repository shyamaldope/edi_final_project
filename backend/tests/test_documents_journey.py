"""Journey v2, J3 (Steps 4 to 6): documents only for schemes still possible, results with
zero documents, and "What changed" after a document is confirmed."""

from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.intake import service as intake
from app.models import Document, ExtractedField, Role, User
from app.results.service import student_results
from app.schemes.real_catalogue import load_real_schemes
from tests.conftest import auth_header, login, make_user
from tests.test_conversation import CASES, _persona_values

OBC_STUDENT = {
    "gender": "female",
    "category": "OBC",
    "domicile_state": "MH",
    "course_level": "ug",
    "course_stream": "engineering",
    "course_year": 2,
    "date_of_birth": "2005-04-01",
}


def _student(client: TestClient, db: Session, email: str) -> tuple[User, dict[str, str]]:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, email)
    return user, auth_header(login(client, email))


def _income_certificate(db: Session, user: User, income: int) -> Document:
    """A read, not yet confirmed income certificate (synthetic values)."""
    doc = Document(
        user_id=user.id,
        doc_type="income_certificate",
        filename="income.pdf",
        mime="application/pdf",
        size_bytes=512,
        storage_path="x",
        sha256="2" * 64,
        status="ready",
        confirmed=False,
    )
    db.add(doc)
    db.flush()
    db.add(
        ExtractedField(
            document_id=doc.id,
            name="annual_family_income",
            value=income,
            confidence=0.95,
            method="ocr",
        )
    )
    db.commit()
    return doc


def _statuses(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    body = client.get("/api/results", headers=headers).json()
    return {r["scheme_id"]: r["status"] for r in body["results"]}


def test_results_are_visible_with_zero_documents(client: TestClient, db: Session) -> None:
    user, headers = _student(client, db, "nodocs@example.test")
    intake.confirm_answers(db, user.id, {**OBC_STUDENT, "annual_family_income": 150000})
    db.commit()
    body = client.get("/api/results", headers=headers).json()
    assert body["results"], "results must be shown before any document"
    assert body["disclaimer"] == "Pre-check only. Final verification by the government authority."
    assert client.get("/api/documents", headers=headers).json() == []  # truly zero documents
    shown = [r for r in body["results"] if r["scheme_id"] not in body["not_relevant"]]
    # With no document at all the engine still gives a status for every scheme shown.
    assert {r["status"] for r in shown} <= {
        "ELIGIBLE",
        "ELIGIBLE_BUT_DOCUMENT_ISSUES",
        "CANNOT_DECIDE",
        "NOT_ELIGIBLE",
    }
    summary = client.get("/api/intake/summary", headers=headers).json()
    assert sum(summary["counts"].values()) == len(shown)


def test_what_changed_after_confirming_a_document(client: TestClient, db: Session) -> None:
    user, headers = _student(client, db, "changed@example.test")
    intake.confirm_answers(db, user.id, OBC_STUDENT)  # income not answered
    db.commit()
    # Above every income limit of the OBC/NSP schemes: their "need more information" becomes
    # "not eligible" once the certificate is confirmed.
    doc = _income_certificate(db, user, 900000)
    before = _statuses(client, headers)  # the unconfirmed certificate is not used

    r = client.post(f"/api/documents/{doc.id}/confirm", headers=headers)
    assert r.status_code == 200
    changed = r.json()["what_changed"]
    after = _statuses(client, headers)
    results = client.get("/api/results", headers=headers).json()
    not_relevant = set(results["not_relevant"])

    # Every reported move is exactly the engine's own before -> after, and nothing is missed.
    assert changed["moved"], "a confirmed income must change some result"
    for move in changed["moved"]:
        assert move["before"] == before[move["scheme_id"]]
        assert move["after"] == after[move["scheme_id"]]
    reported = {m["scheme_id"] for m in changed["moved"]}
    for sid in after:
        if sid not in not_relevant and before[sid] != after[sid]:
            assert sid in reported, sid

    # "Still needs" names only documents for schemes the student can still get.
    for need in changed["still_needs"]:
        assert need["doc_type"] != "income_certificate"  # just confirmed
        for sid in need["schemes"]:
            assert sid not in not_relevant and after[sid] != "NOT_ELIGIBLE", sid

    # Confirming again changes nothing.
    again = client.post(f"/api/documents/{doc.id}/confirm", headers=headers).json()
    assert again["what_changed"]["moved"] == []


def test_what_changed_says_so_when_no_result_moves(client: TestClient, db: Session) -> None:
    """Rs 1.5 lakh is within the limits, but other answers are still missing, so no result
    moves yet. The message says that, and how many questions are still open."""
    user, headers = _student(client, db, "nomove@example.test")
    intake.confirm_answers(db, user.id, OBC_STUDENT)
    db.commit()
    doc = _income_certificate(db, user, 150000)
    changed = client.post(f"/api/documents/{doc.id}/confirm", headers=headers).json()[
        "what_changed"
    ]
    assert changed["moved"] == []
    assert changed["questions_open"] > 0


def test_other_document_answers_carry_no_what_changed(client: TestClient, db: Session) -> None:
    user, headers = _student(client, db, "nochange@example.test")
    doc = _income_certificate(db, user, 150000)
    body = client.get(f"/api/documents/{doc.id}", headers=headers).json()
    assert body["what_changed"] is None  # only the confirm answer carries it


def test_no_document_is_requested_for_a_scheme_the_student_cannot_get(db: Session) -> None:
    """For every reference persona: every document the results ask for (roadmap
    "missing document" steps) belongs to a scheme that is relevant and not NOT_ELIGIBLE."""
    load_real_schemes(db)
    as_of = date.today()
    requested = 0
    for n, persona in enumerate(CASES["personas"]):
        values: dict[str, Any] = _persona_values(persona)
        user = make_user(db, Role.STUDENT, f"docs{n}@example.test")
        intake.confirm_answers(db, user.id, values)
        res = student_results(db, user.id, as_of)
        status = {r.scheme_id: r.status for r in res.results}
        for item in res.roadmap:
            if item.code != "missing_document":
                continue
            requested += 1
            for sid in item.affected_schemes:
                assert sid not in res.not_relevant, (persona["id"], item.document_type, sid)
                assert status[sid] != "NOT_ELIGIBLE", (persona["id"], item.document_type, sid)
    assert requested > 100


# ------------------------------------------------------------------ section 3 wording


def test_every_source_method_has_a_section_3_status() -> None:
    from typing import get_args

    from app.results.basis import VALUE_STATUS, value_status
    from app.rules.profile import SourceMethod

    assert set(VALUE_STATUS) == set(get_args(SourceMethod))
    assert value_status("qr") == value_status("digilocker") == "issuer_signed"
    assert value_status("ocr") == value_status("pdf_text") == "from_document"
    assert value_status("typed") == "typed"
    assert value_status("something_new") == "candidate"  # never shown as more than that


def test_report_says_what_each_result_is_based_on_and_never_calls_values_verified(
    db: Session,
) -> None:
    from app.results.basis import BASED_ON_TEXT
    from app.results.report import report_html

    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "report@example.test")
    intake.confirm_answers(db, user.id, {**OBC_STUDENT, "annual_family_income": 150000})
    results = student_results(db, user.id, date.today())
    html = report_html(results, "Synthetic Student")
    assert html.count("Based on:") == len(results.results)
    assert BASED_ON_TEXT["typed"] in html  # no document yet: only what the student told us
    assert "Pre-check only. Final verification by the government authority." in html
    lowered = html.lower()
    for phrase in ("verified document", "verified benefit", "manual verification required"):
        assert phrase not in lowered, phrase


def test_assistant_texts_never_call_documents_verified() -> None:
    from app.agent.guardrails import MESSAGES
    from app.agent.mock_planner import TEXT

    for table in (MESSAGES, TEXT):
        for texts in table.values():
            assert "verified" not in texts["en"].lower()
            assert "पडताळलेल्या" not in texts["mr"]
            assert "सत्यापित" not in texts["hi"]
