"""Phase 8: institute dashboard, invites, reminders, notifications, operator mode,
DigiLocker (mock), GR change detection, analytics."""

import io
import json
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.digilocker import get_http
from app.core.config import get_settings
from app.digilocker.client import DigiLockerError, make_client
from app.digilocker.importer import DigiLockerImportError, parse_certificate
from app.digilocker.mock_server import PERSONAS, certificate_xml
from app.ingestion.change_detect import check_for_changes
from app.institutions.dashboard import MIN_GROUP, StudentRow, analytics
from app.institutions.seed import seed_college
from app.jobs.tasks import ingest_gr
from app.main import app
from app.models import (
    Consent,
    Document,
    Institution,
    InstitutionMember,
    Notification,
    NotificationPref,
    OperatorSession,
    ReadinessSnapshot,
    Role,
    Source,
    User,
)
from app.notifications import service as notify_service
from app.notifications.notifier import ConsoleNotifier, get_notifier
from app.notifications.service import notify, run_student_jobs
from app.operator.service import purge_expired_sessions
from tests.conftest import auth_header, login, make_user
from tests.test_documents import _student, _upload, fake_ocr, image_bytes  # noqa: F401
from tests.test_review import approve_all, ingest, only_task, reviewer
from tests.test_schemes_api import seed_schemes

TODAY = date(2026, 12, 6)


@pytest.fixture
def outbox() -> Iterator[ConsoleNotifier]:
    notifier = get_notifier()
    assert isinstance(notifier, ConsoleNotifier)
    notifier.outbox.clear()
    yield notifier
    notifier.outbox.clear()


def college(db: Session, n: int = 200) -> Institution:
    seed_schemes(db)
    make_user(db, Role.INSTITUTE_ADMIN, "institute@demo.test")
    inst = seed_college(db, "unused-hash", n=n, today=TODAY)
    db.commit()
    return inst


def institute_headers(client: TestClient) -> dict[str, str]:
    return auth_header(login(client, "institute@demo.test"))


# ------------------------------------------------------------------ dashboard


def test_institution_list_is_scoped_by_role(client: TestClient, db: Session) -> None:
    inst = college(db, n=5)
    make_user(db, Role.SUPER_ADMIN, "root@example.test")
    make_user(db, Role.INSTITUTE_ADMIN, "other-college@example.test")
    make_user(db, Role.REVIEWER, "rev@example.test")
    db.commit()
    own = client.get("/api/institute/institutions", headers=institute_headers(client)).json()
    assert [i["id"] for i in own] == [inst.id]
    root = auth_header(login(client, "root@example.test"))
    listed = client.get("/api/institute/institutions", headers=root).json()
    assert [i["id"] for i in listed] == [inst.id]
    # a super admin opens the dashboard by naming the institution
    board = client.get(f"/api/institute/dashboard?institution_id={inst.id}", headers=root)
    assert board.status_code == 200 and board.json()["total"] == 5
    # a college admin without a college sees an empty list, not someone else's college
    other = auth_header(login(client, "other-college@example.test"))
    assert client.get("/api/institute/institutions", headers=other).json() == []
    # other roles are refused by the API itself
    rev = auth_header(login(client, "rev@example.test"))
    assert client.get("/api/institute/institutions", headers=rev).status_code == 403


def test_dashboard_200_students_under_2_seconds(client: TestClient, db: Session) -> None:
    college(db)
    headers = institute_headers(client)
    started = time.perf_counter()
    r = client.get("/api/institute/dashboard", headers=headers)
    elapsed = time.perf_counter() - started
    assert r.status_code == 200, r.text
    board = r.json()
    assert board["total"] == 200 and sum(board["counts"].values()) == 200
    assert elapsed < 2.0, elapsed  # SPEC F14 AC
    assert board["counts"]["not_shared"] > 0 and board["top_issues"]
    hidden = [row for row in board["rows"] if row["status"] == "not_shared"]
    assert all(row["issues"] == [] and row["eligible"] == 0 for row in hidden)  # privacy
    # filters
    obc = client.get("/api/institute/dashboard?category=OBC", headers=headers).json()
    assert obc["total"] > 0 and all(row["category"] == "OBC" for row in obc["rows"])
    ready = client.get("/api/institute/dashboard?status=ready", headers=headers).json()
    assert all(row["status"] == "ready" for row in ready["rows"])


def test_export_csv_and_analytics(client: TestClient, db: Session) -> None:
    college(db)
    headers = institute_headers(client)
    csv_text = client.get("/api/institute/export.csv", headers=headers).text
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("name,email,course,year,category,status") and len(lines) == 201
    stats = client.get("/api/institute/analytics", headers=headers).json()
    assert stats["min_group"] == MIN_GROUP
    for group in stats["by_district"] + stats["by_category"]:
        assert group["students"] >= MIN_GROUP or group["with_issue"] is None


def test_small_groups_are_hidden() -> None:
    def row(i: int, district: str) -> StudentRow:
        return StudentRow(
            user_id=i,
            name="",
            email="",
            course_stream=None,
            course_year=None,
            category=None,
            district=district,
            status="issues",
            eligible=0,
            issues=["expired:income_certificate"],
            checked_at=None,
        )

    rows = [row(i, "Pune") for i in range(12)] + [row(100 + i, "Tiny") for i in range(3)]
    result = analytics(rows)
    groups = {g.group: g for g in result.by_district}
    assert groups["Pune"].with_issue == 12
    assert "Tiny" not in groups and groups["other (small groups)"].with_issue is None


def test_dashboard_access_rules(client: TestClient, db: Session) -> None:
    college(db, n=12)
    student = _student(client, db)
    assert client.get("/api/institute/dashboard", headers=student).status_code == 403
    make_user(db, Role.INSTITUTE_ADMIN, "other@college.test")  # admin of no institute
    other = auth_header(login(client, "other@college.test"))
    assert client.get("/api/institute/dashboard", headers=other).status_code == 404


def test_invite_join_and_snapshot(client: TestClient, db: Session) -> None:
    inst = college(db, n=12)
    headers = institute_headers(client)
    csv_file = (
        "email,course_stream,course_year,category,district\n"
        "student@example.test,engineering,2,obc,Pune\n"
    )
    invites = client.post(
        "/api/institute/invites",
        headers=headers,
        files={"file": ("s.csv", io.BytesIO(csv_file.encode()))},
    ).json()
    token = invites[0]["link"].rsplit("/", 1)[1]
    student = _student(client, db)
    joined = client.post("/api/institutions/join", json={"token": token}, headers=student)
    assert joined.status_code == 200 and joined.json()["sharing"] is False
    again = client.post("/api/institutions/join", json={"token": token}, headers=student)
    assert again.status_code == 404  # an invite works once
    user = db.scalar(select(User).where(User.email == "student@example.test"))
    assert user is not None
    member = db.scalar(select(InstitutionMember).where(InstitutionMember.user_id == user.id))
    assert member is not None and member.category == "OBC" and member.institution_id == inst.id
    # results compute the snapshot; the college only sees it after the share consent
    client.get("/api/results", headers=student)
    assert db.get(ReadinessSnapshot, user.id) is not None
    row = next(
        r
        for r in client.get("/api/institute/dashboard", headers=headers).json()["rows"]
        if r["user_id"] == user.id
    )
    assert row["status"] == "not_shared"
    client.post(
        "/api/consents", json={"purpose": "share_institute", "granted": True}, headers=student
    )
    row = next(
        r
        for r in client.get("/api/institute/dashboard", headers=headers).json()["rows"]
        if r["user_id"] == user.id
    )
    assert row["status"] == "not_started"


def test_bulk_reminders_respect_consent_and_run_once_a_day(
    client: TestClient, db: Session, outbox: ConsoleNotifier
) -> None:
    college(db, n=60)
    headers = institute_headers(client)
    first = client.post(
        "/api/institute/reminders", json={"status": "issues"}, headers=headers
    ).json()
    assert first["sent"] > 0 and first["skipped"] > 0  # some never opted in
    assert len(outbox.outbox) == first["sent"]
    for email in outbox.outbox:
        user = db.scalar(select(User).where(User.email == email.to))
        assert user is not None
        assert db.scalar(select(NotificationPref).where(NotificationPref.user_id == user.id))
        assert "Pre-check only" in email.body
    second = client.post(
        "/api/institute/reminders", json={"status": "issues"}, headers=headers
    ).json()
    assert second["sent"] == 0  # de-duplicated for today


# ------------------------------------------------------------------ notifications


def test_prefs_and_report_email(client: TestClient, db: Session, outbox: ConsoleNotifier) -> None:
    seed_schemes(db)
    headers = _student(client, db)
    assert (
        client.post("/api/notifications/report", headers=headers).json()["result"] == "no_consent"
    )
    client.post(
        "/api/consents", json={"purpose": "notifications", "granted": True}, headers=headers
    )
    bad = client.put("/api/notifications/prefs", json={"kinds": ["spam"]}, headers=headers)
    assert bad.status_code == 422
    prefs = client.put("/api/notifications/prefs", json={"kinds": ["reminders"]}, headers=headers)
    assert prefs.json()["kinds"] == ["reminders"] and prefs.json()["consent"] is True
    assert (
        client.post("/api/notifications/report", headers=headers).json()["result"] == "console_only"
    )
    assert "Demo" in outbox.outbox[-1].body and "Pre-check only" in outbox.outbox[-1].body
    history = client.get("/api/notifications", headers=headers).json()
    assert history[0]["kind"] == "report" and history[0]["channel"] == "console"


def test_emails_mask_aadhaar(db: Session, outbox: ConsoleNotifier) -> None:
    user = make_user(db, Role.STUDENT)
    db.add(Consent(user_id=user.id, purpose="notifications", granted=True))
    db.commit()
    notify(db, user, "report", {"lines": "Aadhaar 2345 6789 0123"})
    assert "2345 6789 0123" not in outbox.outbox[-1].body and "0123" in outbox.outbox[-1].body


def test_daily_jobs_reminders_deadlines_and_updates(
    client: TestClient, db: Session, outbox: ConsoleNotifier, monkeypatch: pytest.MonkeyPatch
) -> None:
    college(db, n=40)
    users = db.scalars(select(Consent.user_id).where(Consent.purpose == "notifications")).all()
    for user_id in users:
        for kind in ("reminders", "deadlines", "scheme_updates"):
            db.add(NotificationPref(user_id=user_id, kind=kind))
    db.commit()
    end = TODAY + timedelta(days=5)
    monkeypatch.setattr(notify_service, "_window_end", lambda _db, _sid: end)
    today = datetime.now(UTC).date()  # schemes were published "today" by the seed
    sent = run_student_jobs(db, today)
    db.commit()
    assert sent["reminders"] > 0 and sent["scheme_updates"] > 0
    again = run_student_jobs(db, today)
    assert again == {"reminders": 0, "deadlines": 0, "scheme_updates": 0}  # de-duplicated
    monkeypatch.setattr(notify_service, "_window_end", lambda _db, _sid: today + timedelta(days=3))
    assert run_student_jobs(db, today)["deadlines"] > 0
    kinds = set(db.scalars(select(Notification.kind)))
    assert {"reminders", "deadlines", "scheme_updates"} <= kinds


def test_notification_email_update_rich_report_and_failure_handling(
    client: TestClient, db: Session, outbox: ConsoleNotifier
) -> None:
    import smtplib

    from app.notifications.notifier import SmtpNotifier

    seed_schemes(db)
    headers = _student(client, db)
    client.post(
        "/api/consents", json={"purpose": "notifications", "granted": True}, headers=headers
    )
    # Invalid email rejected
    assert (
        client.patch(
            "/api/notifications/email", json={"email": "not-an-email"}, headers=headers
        ).status_code
        == 422
    )
    # Valid email updated and persisted
    upd = client.patch(
        "/api/notifications/email", json={"email": "student.updated@example.com"}, headers=headers
    )
    assert upd.status_code == 200 and upd.json()["email"] == "student.updated@example.com"
    assert (
        client.get("/api/notifications/prefs", headers=headers).json()["email"]
        == "student.updated@example.com"
    )

    # Rich report includes HTML + Eligibility Summary + Document Readiness + Applications
    rep = client.post("/api/notifications/report", headers=headers)
    assert rep.status_code == 200 and rep.json()["result"] == "console_only"
    last_mail = outbox.outbox[-1]
    assert last_mail.to == "student.updated@example.com"
    assert last_mail.html_body and "Eligibility Summary" in last_mail.html_body
    assert "Document Readiness" in last_mail.body
    assert "Application Preparation Status" in last_mail.html_body

    # History shows recipient and status
    hist = client.get("/api/notifications", headers=headers).json()
    assert hist[0]["recipient"] == "student.updated@example.com"
    assert hist[0]["status"] == "console_only"

    # SMTP auth/connection failure is recorded safely as status="failed"
    class FailingSmtp(SmtpNotifier):
        def send(self, email: object) -> None:
            raise smtplib.SMTPAuthenticationError(535, b"auth failed")

    user = db.scalar(select(User).where(User.email == "student.updated@example.com"))
    assert user is not None
    status = notify(db, user, "report", {"lines": "test"}, notifier=FailingSmtp("h", 587, "a@b.c"))
    db.commit()
    assert status == "failed"
    hist2 = client.get("/api/notifications", headers=headers).json()
    assert hist2[0]["status"] == "failed"
    assert hist2[0]["error"] == "SMTPAuthenticationError"


def test_real_smtp_wire_delivery(tmp_path: object) -> None:
    """Exercise SmtpNotifier against a real local TCP SMTP listener."""
    import socket
    import threading

    from app.notifications.notifier import Email, SmtpNotifier

    received: list[bytes] = []
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def handle() -> None:
        conn, _ = srv.accept()
        with conn:
            conn.sendall(b"220 localhost ESMTP\r\n")
            data_mode = False
            buf = b""
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                if data_mode:
                    if b"\r\n.\r\n" in buf:
                        received.append(buf)
                        conn.sendall(b"250 OK\r\n")
                        data_mode = False
                        buf = b""
                elif b"\r\n" in buf:
                    line, buf = buf.split(b"\r\n", 1)
                    cmd = line.decode("ascii", "ignore").upper()
                    if cmd.startswith(("EHLO", "HELO")):
                        conn.sendall(b"250 localhost\r\n")
                    elif cmd.startswith(("MAIL FROM", "RCPT TO")):
                        conn.sendall(b"250 OK\r\n")
                    elif cmd.startswith("DATA"):
                        conn.sendall(b"354 End with .\r\n")
                        data_mode = True
                    elif cmd.startswith("QUIT"):
                        conn.sendall(b"221 Bye\r\n")
                        break

    t = threading.Thread(target=handle, daemon=True)
    t.start()
    try:
        notifier = SmtpNotifier("127.0.0.1", port, "no-reply@edi.local", use_tls=False)
        notifier.send(
            Email(
                to="student@example.com",
                subject="ClearElig Report",
                body="Plain text body",
                html_body="<p>HTML body</p>",
            )
        )
    finally:
        t.join(timeout=3)
        srv.close()

    assert len(received) == 1
    raw = received[0].decode("utf-8", "ignore")
    assert "Subject: ClearElig Report" in raw
    assert "Plain text body" in raw and "<p>HTML body</p>" in raw


def test_per_student_recipient_isolation_and_sender_separation(
    client: TestClient, db: Session
) -> None:
    """Two students receive their own emails at their own saved addresses, never the sender."""
    from app.notifications.notifier import Email

    seed_schemes(db)
    make_user(db, Role.STUDENT, "alpha@example.test")
    make_user(db, Role.STUDENT, "beta@example.test")
    hdr_a = auth_header(login(client, "alpha@example.test"))
    hdr_b = auth_header(login(client, "beta@example.test"))

    for hdr in (hdr_a, hdr_b):
        client.post(
            "/api/consents", json={"purpose": "notifications", "granted": True}, headers=hdr
        )

    assert (
        client.patch(
            "/api/notifications/email", json={"email": "alpha.custom@example.com"}, headers=hdr_a
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/notifications/email", json={"email": "beta.custom@example.com"}, headers=hdr_b
        ).status_code
        == 200
    )

    sent_emails: list[Email] = []

    class CaptureNotifier:
        name = "smtp"

        def send(self, email: Email) -> None:
            sent_emails.append(email)

    notifier = CaptureNotifier()
    user_a = db.scalar(select(User).where(User.email == "alpha.custom@example.com"))
    user_b = db.scalar(select(User).where(User.email == "beta.custom@example.com"))
    assert user_a is not None and user_b is not None

    assert notify(db, user_a, "report", {"lines": "Alpha only"}, notifier=notifier) == "sent"
    assert notify(db, user_b, "report", {"lines": "Beta only"}, notifier=notifier) == "sent"
    db.commit()

    assert [e.to for e in sent_emails] == ["alpha.custom@example.com", "beta.custom@example.com"]
    assert "Alpha only" in sent_emails[0].body and "Beta only" not in sent_emails[0].body
    assert "Beta only" in sent_emails[1].body and "Alpha only" not in sent_emails[1].body

    hist_a = client.get("/api/notifications", headers=hdr_a).json()
    hist_b = client.get("/api/notifications", headers=hdr_b).json()
    assert all(item["recipient"] == "alpha.custom@example.com" for item in hist_a)
    assert all(item["recipient"] == "beta.custom@example.com" for item in hist_b)


# ------------------------------------------------------------------ operator mode


def operator(
    client: TestClient, db: Session, email: str = "operator@example.test"
) -> dict[str, str]:
    make_user(db, Role.OPERATOR, email)
    return auth_header(login(client, email))


def test_operator_session_lifecycle(client: TestClient, db: Session, fake_ocr: None) -> None:  # noqa: F811
    seed_schemes(db)
    headers = operator(client, db)
    assert (
        client.post(
            "/api/operator/sessions", json={"citizen_consent": False}, headers=headers
        ).status_code
        == 422
    )
    session = client.post("/api/operator/sessions", json={"citizen_consent": True}, headers=headers)
    assert session.status_code == 201
    sid = session.json()["id"]
    up = client.post(
        f"/api/operator/sessions/{sid}/documents",
        headers=headers,
        files={"file": ("doc.jpg", io.BytesIO(image_bytes()))},
    )
    assert up.status_code == 201, up.text
    docs = client.get(f"/api/operator/sessions/{sid}/documents", headers=headers).json()
    assert docs[0]["doc_type"] == "income_certificate"
    results = client.get(f"/api/operator/sessions/{sid}/results", headers=headers).json()
    assert results["disclaimer"].startswith("Pre-check only") and results["results"]
    pdf = client.get(f"/api/operator/sessions/{sid}/checklist.pdf", headers=headers)
    assert pdf.content.startswith(b"%PDF")
    # another operator cannot open it
    other = operator(client, db, "other-op@example.test")
    assert client.get(f"/api/operator/sessions/{sid}/results", headers=other).status_code == 404
    citizen_id = db.get(OperatorSession, sid).citizen_user_id  # type: ignore[union-attr]
    stored = db.scalars(select(Document.storage_path).where(Document.user_id == citizen_id)).all()
    assert client.delete(f"/api/operator/sessions/{sid}", headers=headers).status_code == 204
    db.expire_all()
    assert db.get(User, citizen_id) is None  # account and everything with it deleted
    assert db.scalar(select(Document).where(Document.user_id == citizen_id)) is None
    assert all(path is None or not Path(path).exists() for path in stored)
    assert client.get(f"/api/operator/sessions/{sid}/results", headers=headers).status_code == 410


def test_expired_operator_sessions_are_purged(client: TestClient, db: Session) -> None:
    headers = operator(client, db)
    sid = client.post(
        "/api/operator/sessions", json={"citizen_consent": True}, headers=headers
    ).json()["id"]
    session = db.get(OperatorSession, sid)
    assert session is not None
    citizen_id = session.citizen_user_id
    assert purge_expired_sessions(db, datetime.now(UTC) + timedelta(hours=2)) == 1
    db.commit()
    assert db.get(User, citizen_id) is None


# ------------------------------------------------------------------ DigiLocker (mock)


@pytest.fixture
def through_testclient(client: TestClient) -> Iterator[None]:
    """Server-to-server calls of the DigiLocker client go to the mock via the TestClient."""

    def http(
        method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        path = url.removeprefix(get_settings().api_internal_url)
        r = client.request(method, path, headers=headers, content=body)
        return r.status_code, r.content

    app.dependency_overrides[get_http] = lambda: http
    yield
    app.dependency_overrides.pop(get_http, None)


def test_digilocker_mock_flow_imports_high_trust_documents(
    client: TestClient, db: Session, through_testclient: None
) -> None:
    seed_schemes(db)
    headers = _student(client, db)
    assert client.get("/api/digilocker/status").json() == {
        "mode": "mock",
        "enabled": True,
        "mock": True,
    }
    url = client.post("/api/digilocker/start", headers=headers).json()["authorize_url"]
    parts = urlparse(url)
    params = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert params["code_challenge_method"] == "S256" and "state" in params
    path = parts.path  # /api/mock-digilocker/public/oauth2/1/authorize
    page = client.get(path, params=params)
    assert "MOCK DigiLocker" in page.text and "Priya Sunil Patil" in page.text
    decision = client.post(
        path,
        data={
            "redirect_uri": params["redirect_uri"],
            "state": params["state"],
            "code_challenge": params["code_challenge"],
            "decision": "allow",
            "persona": "priya",
        },
        follow_redirects=False,
    )
    back = urlparse(decision.headers["location"])
    assert back.path == "/api/digilocker/callback"
    done = client.get(f"{back.path}?{back.query}", follow_redirects=False)
    assert done.headers["location"].endswith("digilocker=imported&count=4")
    docs = client.get("/api/documents", headers=headers).json()
    assert {d["doc_type"] for d in docs} == {
        "income_certificate",
        "caste_certificate",
        "caste_validity_certificate",
        "domicile_certificate",
    }
    report = client.get("/api/consistency", headers=headers).json()
    category = report["profile"]["values"]["category"]
    assert category["value"] == "OBC" and category["source"]["trust"] == "high"
    assert category["source"]["method"] == "digilocker"
    # the code works once (replay refused) and importing again adds nothing
    replay = client.get(f"{back.path}?{back.query}", follow_redirects=False)
    assert replay.headers["location"].endswith("digilocker=error")


def test_digilocker_refusals(client: TestClient, db: Session, through_testclient: None) -> None:
    headers = _student(client, db)
    bad_state = client.get("/api/digilocker/callback?state=forged&code=x", follow_redirects=False)
    assert bad_state.headers["location"].endswith("digilocker=error")
    url = client.post("/api/digilocker/start", headers=headers).json()["authorize_url"]
    params = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    denied = client.get(
        f"/api/digilocker/callback?state={params['state']}&error=access_denied",
        follow_redirects=False,
    )
    assert denied.headers["location"].endswith("digilocker=denied")
    # PKCE: a token request with the wrong verifier is refused by the mock
    code_page = client.post(
        urlparse(url).path,
        data={
            "redirect_uri": params["redirect_uri"],
            "state": params["state"],
            "code_challenge": params["code_challenge"],
            "decision": "allow",
        },
        follow_redirects=False,
    )
    code = parse_qs(urlparse(code_page.headers["location"]).query)["code"][0]
    token = client.post(
        "/api/mock-digilocker/public/oauth2/1/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": "MOCK_CLIENT",
            "redirect_uri": params["redirect_uri"],
            "code_verifier": "wrong",
        },
    )
    assert token.status_code == 400


def test_digilocker_real_mode_disabled_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGILOCKER_MODE", "real")
    get_settings.cache_clear()
    try:
        with pytest.raises(DigiLockerError):
            make_client(get_settings())
    finally:
        monkeypatch.delenv("DIGILOCKER_MODE")
        get_settings.cache_clear()


def test_certificate_xml_parsing() -> None:
    xml = certificate_xml(PERSONAS["priya"], "INCER", TODAY).encode()
    doc_type, raw = parse_certificate(xml)
    assert doc_type == "income_certificate"
    assert raw["annual_family_income"] == "240000" and raw["financial_year"] == "2026-27"
    assert "gender" not in raw  # not a field of income certificates
    with pytest.raises(DigiLockerImportError):
        parse_certificate(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><Certificate/>')


# ------------------------------------------------------------------ GR change detection


@pytest.fixture
def allow_gr_host(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("INGEST_ALLOWED_HOSTS", "gr.example.test")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("INGEST_ALLOWED_HOSTS")
    get_settings.cache_clear()


def test_changed_gr_is_detected_and_diffed(
    client: TestClient, db: Session, allow_gr_host: None
) -> None:
    headers = reviewer(client, db)
    ingest(client, headers)
    first = only_task(client, headers)
    approve_all(client, headers, first)
    client.post(f"/api/review/tasks/{first['id']}/publish", headers=headers)
    source = db.scalars(select(Source).order_by(Source.id.desc())).first()
    assert source is not None
    source.url = "https://gr.example.test/hostel.pdf"  # pretend it came from a URL
    db.commit()
    original = Path(source.storage_path).read_bytes()

    unchanged, jobs = check_for_changes(
        db, fetch=lambda url: b"" if url.endswith("robots.txt") else original
    )
    assert [r.status for r in unchanged] == ["unchanged"] and jobs == []

    from app.schemes.catalog import DATA_DIR  # noqa: PLC0415

    gr = json.loads(
        (DATA_DIR / "synthetic_grs" / "gr_syn_hostel_allowance.json").read_text("utf-8")
    )
    changed_text = "\f".join("\n".join(p) for p in gr["pages"]).replace("6,00,000", "7,00,000")

    def fetch(url: str) -> bytes:
        return b"" if url.endswith("robots.txt") else changed_text.encode()

    results, jobs = check_for_changes(db, fetch=fetch)
    db.commit()
    assert results[0].status == "changed" and len(jobs) == 1
    ingest_gr.delay(jobs[0])
    task = only_task(client, headers)
    assert task["has_changes"] is True
    changed: list[dict[str, Any]] = task["diff"]["changed"]
    assert [(c["field"], c["old"]["value"], c["new"]["value"]) for c in changed] == [
        ("annual_family_income", 600000, 700000)
    ]
    # the API endpoint runs the same check
    api = client.post("/api/admin/sources/check-changes", headers=headers)
    assert api.status_code == 200


# ------------------------------------------------------------------ data rights (SPEC §9)


def test_export_and_delete_my_data(client: TestClient, db: Session, fake_ocr: None) -> None:  # noqa: F811
    seed_schemes(db)
    headers = _student(client, db)
    _upload(client, headers, image_bytes())
    client.get("/api/results", headers=headers)  # writes a readiness snapshot
    data = client.get("/api/me/export", headers=headers).json()
    assert data["user"]["email"] == "student@example.test"
    assert data["documents"] and data["extracted_fields"] and data["consents"]
    assert data["readiness_snapshots"]
    text = json.dumps(data)
    assert (
        "password_hash" not in text and "storage_path" not in text and "refresh_tokens" not in data
    )
    user = db.scalar(select(User).where(User.email == "student@example.test"))
    assert user is not None
    uid = user.id
    stored = db.scalars(select(Document.storage_path).where(Document.user_id == uid)).all()
    assert client.delete("/api/me", headers=headers).status_code == 204
    db.expunge_all()
    assert db.get(User, uid) is None
    assert db.scalar(select(Document).where(Document.user_id == uid)) is None
    assert db.get(ReadinessSnapshot, uid) is None
    assert all(path is None or not Path(path).exists() for path in stored)
    assert client.get("/api/auth/me", headers=headers).status_code == 401
