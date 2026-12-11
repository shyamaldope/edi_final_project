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
    make_user(db, Role.OPERATOR, "rev@example.test")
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
    assert again.status_code == 409  # an invite works once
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


def test_invite_preview_send_failure_resend_revoke_expiry_and_new_registration(
    client: TestClient, db: Session, outbox: ConsoleNotifier, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models import InstitutionInvite

    inst = college(db, n=2)
    headers = institute_headers(client)
    # 1. Preview CSV with ready, duplicate, and invalid rows
    csv_file = (
        "email,course_stream,course_year,category,district\n"
        "newbie@example.test,engineering,1,obc,Pune\n"
        "newbie@example.test,engineering,1,obc,Pune\n"
        "not-an-email,engineering,1,obc,Pune\n"
        "student001@demo-college.test,engineering,1,obc,Pune\n"
    )
    prev = client.post(
        "/api/institute/invites/preview",
        headers=headers,
        files={"file": ("s.csv", io.BytesIO(csv_file.encode()))},
    )
    assert prev.status_code == 200
    pdata = prev.json()
    assert pdata["ready"] == 1 and pdata["duplicate"] == 1 and pdata["invalid"] == 1
    assert pdata["already_member"] == 1

    # 2. Send invitations -> email delivered to outbox with institute name and /join/<token>
    ready_rows = [r for r in pdata["rows"] if r["status"] == "ready"]
    sent_res = client.post(
        "/api/institute/invites/send", json={"rows": ready_rows}, headers=headers
    )
    assert sent_res.status_code == 200
    sjson = sent_res.json()
    assert sjson["sent"] == 1 and sjson["failed"] == 0 and sjson["delivery_mode"] == "console"
    assert len(outbox.outbox) == 1
    assert inst.name in outbox.outbox[0].subject
    token = sjson["invitations"][0]["link"].rsplit("/", 1)[1]

    # 3. Email mismatch: a different logged-in student cannot accept newbie's invite
    other_headers = _student(client, db, "other-student@example.test")
    assert (
        client.post(
            "/api/institutions/join", json={"token": token}, headers=other_headers
        ).status_code
        == 403
    )

    # 4. New student inspects invite, requests verification code, registers & links
    info = client.get(f"/api/institutions/invite/{token}")
    assert info.status_code == 200 and info.json()["account_exists"] is False
    code_res = client.post(f"/api/institutions/invite/{token}/send-code")
    assert code_res.status_code == 200
    # Extract 6-digit code from the email sent to outbox
    import re

    m = re.search(r"(\d{6})", outbox.outbox[-1].body)
    assert m is not None
    code = m.group(1)
    reg_res = client.post(
        f"/api/institutions/invite/{token}/register",
        json={
            "full_name": "New Student",
            "password": "StrongPass123",
            "code": code,
            "preferred_language": "en",
        },
    )
    assert reg_res.status_code == 200
    assert reg_res.json()["membership"]["institution_id"] == inst.id
    assert reg_res.json()["membership"]["sharing"] is False

    # 5. Delivery failure handling + resend + revoke + expiry
    def fail_send(_email: Any) -> None:
        raise OSError("smtp_down")

    monkeypatch.setattr(outbox, "send", fail_send)
    fail_res = client.post(
        "/api/institute/invites/send",
        json={"rows": [{"email": "fail@example.test"}]},
        headers=headers,
    ).json()
    assert fail_res["sent"] == 0 and fail_res["failed"] == 1
    assert fail_res["invitations"][0]["delivery_status"] == "failed"

    monkeypatch.undo()
    inv_list = client.get("/api/institute/invites", headers=headers).json()
    assert inv_list["summary"]["total_invited"] == 2
    assert inv_list["summary"]["expired_or_failed"] == 1
    fail_id = next(i["id"] for i in inv_list["invitations"] if i["email"] == "fail@example.test")

    # Resend rotates token & succeeds
    resend = client.post(f"/api/institute/invites/{fail_id}/resend", headers=headers)
    assert resend.status_code == 200 and resend.json()["sent"] == 1
    rotated_token = db.get(InstitutionInvite, fail_id).token  # type: ignore[union-attr]

    # Expired invite returns 410
    inv_row = db.get(InstitutionInvite, fail_id)
    assert inv_row is not None
    inv_row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert client.get(f"/api/institutions/invite/{rotated_token}").json()["status"] == "expired"

    # Revoke invite returns 410
    inv_row.expires_at = datetime.now(UTC) + timedelta(days=5)
    db.commit()
    res = client.post(f"/api/institute/invites/{fail_id}/revoke", headers=headers)
    assert res.status_code == 204
    assert client.get(f"/api/institutions/invite/{rotated_token}").json()["status"] == "revoked"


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
    dash0 = client.get("/api/operator/dashboard", headers=headers)
    assert dash0.status_code == 200 and dash0.json()["today_total"] == 0
    assert (
        client.post(
            "/api/operator/sessions", json={"citizen_consent": False}, headers=headers
        ).status_code
        == 422
    )
    session = client.post("/api/operator/sessions", json={"citizen_consent": True}, headers=headers)
    assert session.status_code == 201
    sdata = session.json()
    sid = sdata["id"]
    assert sdata["assistance_id"].startswith("CSC-")
    dash1 = client.get("/api/operator/dashboard", headers=headers).json()
    assert dash1["today_total"] == 1 and dash1["today_active"] == 1
    # Profile form & answers
    pform = client.get(f"/api/operator/sessions/{sid}/profile-form", headers=headers)
    assert pform.status_code == 200 and pform.json()["sections"]
    ans = client.put(
        f"/api/operator/sessions/{sid}/profile-answers",
        json={"annual_family_income": 150000, "category": "OBC"},
        headers=headers,
    )
    assert ans.status_code == 200 and ans.json()["category"] == "OBC"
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
    assert (
        client.delete(
            f"/api/operator/sessions/{sid}?steps_done=consent&steps_done=profile&steps_done=pii_leak",
            headers=headers,
        ).status_code
        == 204
    )
    from app.models import AuditLog

    end_log = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.action == "operator.session_end",
            AuditLog.target == f"operator_session:{sid}",
        )
        .order_by(AuditLog.id.desc())
    )
    assert end_log is not None and end_log.details == {"steps_done": ["consent", "profile"]}
    db.expire_all()
    assert db.get(User, citizen_id) is None  # account and everything with it deleted
    assert db.scalar(select(Document).where(Document.user_id == citizen_id)) is None
    assert all(path is None or not Path(path).exists() for path in stored)
    assert client.get(f"/api/operator/sessions/{sid}/results", headers=headers).status_code == 410
    dash2 = client.get("/api/operator/dashboard", headers=headers).json()
    assert dash2["today_active"] == 0 and dash2["today_completed"] == 1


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


def test_operator_assisted_application_workflow(
    client: TestClient,
    db: Session,
    fake_ocr: None,  # noqa: F811
) -> None:
    from app.models import ApplicationRecord
    from app.schemes.real_catalogue import load_real_schemes
    from tests.test_applications import REAL, _fill_required, _passing_persona

    scheme_id = "mh_obc_fee_freeship"
    load_real_schemes(db, [REAL[scheme_id].model_copy(update={"required_documents": []})])
    headers = operator(client, db)
    sid = client.post(
        "/api/operator/sessions", json={"citizen_consent": True}, headers=headers
    ).json()["id"]

    # Profile + document upload + field edit + confirm (returns what_changed)
    persona = _passing_persona(scheme_id)
    assert (
        client.put(
            f"/api/operator/sessions/{sid}/profile-answers", json=persona, headers=headers
        ).status_code
        == 200
    )
    up = client.post(
        f"/api/operator/sessions/{sid}/documents",
        headers=headers,
        files={"file": ("doc.jpg", io.BytesIO(image_bytes()))},
    )
    assert up.status_code == 201
    doc = up.json()
    doc_id = doc["id"]
    if doc["fields"]:
        fid = doc["fields"][0]["id"]
        edited = client.patch(
            f"/api/operator/sessions/{sid}/documents/{doc_id}/fields/{fid}",
            json={"value": "140000"},
            headers=headers,
        )
        assert edited.status_code == 200
    confirmed = client.post(
        f"/api/operator/sessions/{sid}/documents/{doc_id}/confirm", headers=headers
    )
    assert confirmed.status_code == 200 and confirmed.json()["confirmed"] is True
    assert "what_changed" in confirmed.json()
    assert (
        client.get(f"/api/operator/sessions/{sid}/consistency", headers=headers).status_code == 200
    )

    # Open application autofill workspace for the eligible scheme
    ws = client.get(f"/api/operator/sessions/{sid}/applications/{scheme_id}", headers=headers)
    assert ws.status_code == 200 and ws.json()["fields"]

    # Save draft (including portal readiness), enforce review gate, hand off, track reference
    _fill_required(client, f"/api/operator/sessions/{sid}/applications/{scheme_id}", headers)
    saved = client.post(
        f"/api/operator/sessions/{sid}/applications/{scheme_id}",
        json={"action": "save_draft", "draft": {"father_name": "Sunil Patil"}},
        headers=headers,
    )
    assert saved.status_code == 200
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/applications/{scheme_id}",
            json={"action": "approve", "confirm": False},
            headers=headers,
        ).status_code
        == 422
    )
    approved = client.post(
        f"/api/operator/sessions/{sid}/applications/{scheme_id}",
        json={"action": "approve", "confirm": True},
        headers=headers,
    )
    assert approved.status_code == 200 and approved.json()["workspace"]["stage"] == "approved"
    handoff = client.post(
        f"/api/operator/sessions/{sid}/applications/{scheme_id}",
        json={"action": "hand_off"},
        headers=headers,
    )
    assert handoff.status_code == 200 and handoff.json()["workspace"]["stage"] == "handed_off"
    ref = client.post(
        f"/api/operator/sessions/{sid}/applications/{scheme_id}",
        json={"action": "reference", "reference": "MAHA2026-9988"},
        headers=headers,
    )
    assert ref.status_code == 200
    assert ref.json()["workspace"]["official_reference"] == "MAHA2026-9988"

    # Sheet PDF, Pack ZIP, Dashboard prepared count, and Session extend cap
    assert client.get(
        f"/api/operator/sessions/{sid}/applications/{scheme_id}/sheet.pdf", headers=headers
    ).content.startswith(b"%PDF")
    assert (
        client.get(
            f"/api/operator/sessions/{sid}/applications/{scheme_id}/pack.zip", headers=headers
        ).status_code
        == 200
    )
    dash = client.get("/api/operator/dashboard", headers=headers).json()
    assert dash["applications_prepared"] == 1 and dash["submission_integration_available"] is False

    # Extend requires confirmation, succeeds twice (+60m -> 120m cap), then 409
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/extend",
            json={"citizen_confirmed": False},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/extend",
            json={"citizen_confirmed": True},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/extend",
            json={"citizen_confirmed": True},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/extend",
            json={"citizen_confirmed": True},
            headers=headers,
        ).status_code
        == 409
    )

    # Cleanup removes temporary application records too
    citizen_id = db.get(OperatorSession, sid).citizen_user_id  # type: ignore[union-attr]
    assert client.delete(f"/api/operator/sessions/{sid}", headers=headers).status_code == 204
    db.expire_all()
    assert (
        db.scalar(select(ApplicationRecord).where(ApplicationRecord.user_id == citizen_id)) is None
    )


def test_marksheet_extraction_multiple_qualifications_and_autofill(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: marksheet academic fields + multiple qualifications (10th/12th/Diploma/UG)
    must all be extracted, preserved separately, and autofilled into official scheme forms."""
    from app.documents import ocr as ocr_mod
    from app.documents import pipeline as doc_pipeline
    from app.schemes.real_catalogue import load_real_schemes
    from tests.test_applications import REAL, _passing_persona

    load_real_schemes(
        db,
        [
            REAL["mh_dte_shahu_fee_ebc"],
            REAL["in_nsp_pwd_pre_matric"],
        ],
    )
    headers = operator(client, db)
    sid = client.post(
        "/api/operator/sessions", json={"citizen_consent": True}, headers=headers
    ).json()["id"]
    persona = _passing_persona("mh_dte_shahu_fee_ebc")
    persona["course_year"] = 2
    client.put(f"/api/operator/sessions/{sid}/profile-answers", json=persona, headers=headers)

    samples = {
        "ssc.jpg": (
            "STATEMENT OF MARKS\n"
            "Qualification Level: 10th SSC\n"
            "Name: Priya Patil\n"
            "Board: MSBSHSE\n"
            "Passing Year: 2021\n"
            "Percentage: 88.5%\n"
        ),
        "hsc.jpg": (
            "STATEMENT OF MARKS\n"
            "Qualification Level: 12th HSC\n"
            "Name: Priya Patil\n"
            "Board: MSBSHSE\n"
            "Passing Year: 2023\n"
            "Percentage: 82.0%\n"
        ),
        "diploma.jpg": (
            "STATEMENT OF MARKS\n"
            "Qualification Level: Diploma\n"
            "Name: Priya Patil\n"
            "Course: Diploma in Computer Engineering\n"
            "Board: MSBTE\n"
            "Passing Year: 2024\n"
            "Percentage: 91.2%\n"
        ),
        "ug_sem3.jpg": (
            "STATEMENT OF MARKS\n"
            "Qualification Level: UG\n"
            "Name: Priya Patil\n"
            "University: SPPU\n"
            "Passing Year: 2025\n"
            "SGPA: 8.9\n"
            "Percentage: 84.5%\n"
        ),
        "income.jpg": (
            "INCOME CERTIFICATE\n"
            "Name: Priya Patil\n"
            "Annual Family Income: Rs. 1,50,000\n"
            "Financial Year: 2025-26\n"
        ),
    }

    def scripted_ocr(_image: Any, page: int = 1) -> ocr_mod.OcrPage:
        text = current_text["text"]
        return ocr_mod.OcrPage(
            page=page,
            method="ocr",
            width=800,
            height=1000,
            lines=[
                ocr_mod.OcrLine(
                    text=ln,
                    confidence=0.95,
                    box=(0.0, i * 0.1, 1.0, i * 0.1 + 0.05),
                )
                for i, ln in enumerate(text.splitlines())
            ],
        )

    current_text = {"text": ""}
    monkeypatch.setattr(doc_pipeline, "ocr_image", scripted_ocr)

    doc_ids = []
    for fname, txt in samples.items():
        current_text["text"] = txt
        up = client.post(
            f"/api/operator/sessions/{sid}/documents",
            headers=headers,
            files={"file": (fname, io.BytesIO(image_bytes()))},
        )
        assert up.status_code == 201, up.text
        doc_ids.append(up.json()["id"])

    for did in doc_ids:
        res = client.post(f"/api/operator/sessions/{sid}/documents/{did}/confirm", headers=headers)
        assert res.status_code == 200

    # Verify all 4 qualification records are preserved separately
    cons = client.get(f"/api/operator/sessions/{sid}/consistency", headers=headers).json()
    levels = [q["qualification_level"] for q in cons["qualifications"]]
    assert levels == ["ssc", "hsc", "diploma", "ug"]

    # Verify DTE Shahu EBC workspace autofills 10th, 12th, Diploma, UG, and Income!
    ws = client.get(
        f"/api/operator/sessions/{sid}/applications/mh_dte_shahu_fee_ebc", headers=headers
    ).json()
    flat = {f["field"]: f for sec in ws["sections"] for f in sec["fields"]}
    assert flat["ssc_percentage"]["value"] == 88.5
    assert flat["ssc_percentage"]["source"] == "document"
    assert flat["hsc_percentage"]["value"] == 82.0
    assert flat["diploma_percentage"]["value"] == 91.2
    assert flat["diploma_passing_year"]["value"] == 2024
    # The printed course name, not the bare stream, so the form shows what the marksheet says.
    assert flat["diploma_course"]["value"] == "Diploma in Computer Engineering"
    assert flat["university"]["value"] == "SPPU"
    assert flat["latest_sgpa"]["value"] == 8.9
    assert flat["annual_family_income"]["value"] == 150000

    # Verify scheme-specific checklist names exact marksheets & reuse
    checklist_by_key = {item["key"]: item for item in ws["detailed_checklist"]}
    assert "marksheet:ssc" in checklist_by_key
    assert checklist_by_key["marksheet:ssc"]["instructions"] == "Upload your 10th SSC marksheet."
    assert checklist_by_key["marksheet:ssc"]["reused"] is True
    assert "marksheet:diploma" in checklist_by_key
    assert checklist_by_key["marksheet:diploma"]["multiple"] is True

    # Verify pre-matric scheme does NOT include Diploma fields
    ws_pre = client.get(
        f"/api/operator/sessions/{sid}/applications/in_nsp_pwd_pre_matric", headers=headers
    ).json()
    pre_fields = {f["field"] for sec in ws_pre["sections"] for f in sec["fields"]}
    assert "diploma_percentage" not in pre_fields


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


def _inst_admin(
    client: TestClient, db: Session, inst: Institution, email: str = "instadmin@example.test"
) -> dict[str, str]:
    user = make_user(db, Role.INSTITUTE_ADMIN, email)
    db.add(InstitutionMember(institution_id=inst.id, user_id=user.id, member_role="admin"))
    db.commit()
    return {"Authorization": f"Bearer {login(client, email)}"}


def test_csv_validation_bom_empty_malformed_and_row_errors(client: TestClient, db: Session) -> None:
    from app.models import InstitutionInvite

    inst = Institution(name="VIT Pune", code="VITP01", district="Pune")
    db.add(inst)
    db.flush()
    admin_headers = _inst_admin(client, db, inst)

    # Empty CSV -> 400 (not 500)
    empty = client.post(
        "/api/institute/invites/preview",
        headers=admin_headers,
        files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
    )
    assert empty.status_code == 400
    assert empty.json()["detail"]["code"] == "empty_csv"

    # Missing email header -> 400 (not 500)
    no_email = client.post(
        "/api/institute/invites/preview",
        headers=admin_headers,
        files={"file": ("bad.csv", io.BytesIO(b"name,course_stream\nA,engineering\n"), "text/csv")},
    )
    assert no_email.status_code == 400
    assert no_email.json()["detail"]["code"] == "missing_email_column"

    # Malformed NUL bytes -> 400 (not 500)
    nul_csv = client.post(
        "/api/institute/invites/preview",
        headers=admin_headers,
        files={"file": ("nul.csv", io.BytesIO(b"email\x00,course_stream\n"), "text/csv")},
    )
    assert nul_csv.status_code == 400
    assert nul_csv.json()["detail"]["code"] == "malformed_csv"

    # UTF-8 BOM + mixed valid/invalid/duplicate rows -> valid rows preserved
    bom_csv = (
        "\ufeffemail,course_stream,course_year,category,district\n"
        "good1@example.test,engineering,2,OBC,Pune\n"
        "bad-email,engineering,2,OBC,Pune\n"
        "badyear@example.test,engineering,9,OBC,Pune\n"
        "badcat@example.test,engineering,2,XYZCAT,Pune\n"
        "good1@example.test,engineering,2,OBC,Pune\n"
        "good2@example.test,diploma,1,SC,Pune\n"
    ).encode()
    prev = client.post(
        "/api/institute/invites/preview",
        headers=admin_headers,
        files={"file": ("students.csv", io.BytesIO(bom_csv), "text/csv")},
    )
    assert prev.status_code == 200, prev.text
    p = prev.json()
    assert p["total"] == 6
    assert p["ready"] == 2
    assert p["invalid"] == 3
    assert p["duplicate"] == 1
    reasons = [r["reason"] for r in p["rows"]]
    assert reasons == [
        None,
        "invalid_email",
        "invalid_course_year",
        "invalid_category",
        "duplicate_in_csv",
        None,
    ]
    # Preview must NOT create DB invite records
    assert db.scalars(select(InstitutionInvite)).all() == []


def test_smtp_config_validation_and_real_smtp_delivery(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket
    import threading

    from app.core.config import get_settings
    from app.notifications.notifier import SmtpConfigError, validate_smtp_config

    # 1. Config validation fails when NOTIFIER=console and require_smtp=True
    with pytest.raises(SmtpConfigError) as exc:
        validate_smtp_config(require_smtp=True)
    assert exc.value.code == "smtp_not_configured"

    # 2. Controlled local SMTP server in a background thread
    received_messages: list[tuple[str, list[str], str]] = []
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]

    def _smtp_server() -> None:
        srv.settimeout(5.0)
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                break
            with conn:
                conn.sendall(b"220 127.0.0.1 ESMTP TestServer\r\n")
                buf = b""
                mail_from = ""
                rcpts: list[str] = []
                in_data = False
                data_lines: list[bytes] = []
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\r\n" in buf:
                        line, buf = buf.split(b"\r\n", 1)
                        if in_data:
                            if line == b".":
                                in_data = False
                                text_msg = b"\r\n".join(data_lines).decode("utf-8", "replace")
                                received_messages.append((mail_from, list(rcpts), text_msg))
                                rcpts.clear()
                                data_lines.clear()
                                conn.sendall(b"250 2.0.0 OK\r\n")
                            else:
                                data_lines.append(line)
                            continue
                        upper = line.upper()
                        if upper.startswith(b"EHLO") or upper.startswith(b"HELO"):
                            conn.sendall(b"250-127.0.0.1\r\n250 OK\r\n")
                        elif upper.startswith(b"MAIL FROM:"):
                            mail_from = line.decode("utf-8", "replace")
                            conn.sendall(b"250 OK\r\n")
                        elif upper.startswith(b"RCPT TO:"):
                            rcpt = line.decode("utf-8", "replace")
                            if "permfail@" in rcpt.lower():
                                conn.sendall(b"550 5.1.1 User unknown\r\n")
                            else:
                                rcpts.append(rcpt)
                                conn.sendall(b"250 OK\r\n")
                        elif upper == b"DATA":
                            in_data = True
                            conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                        elif upper == b"QUIT":
                            conn.sendall(b"221 Bye\r\n")
                            break
                        else:
                            conn.sendall(b"250 OK\r\n")

    t = threading.Thread(target=_smtp_server, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("NOTIFIER", "smtp")
        monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
        monkeypatch.setenv("SMTP_PORT", str(port))
        monkeypatch.setenv("SMTP_USE_TLS", "false")
        monkeypatch.setenv("SMTP_USE_SSL", "false")
        monkeypatch.setenv("SMTP_USERNAME", "")
        monkeypatch.setenv("SMTP_PASSWORD", "")
        monkeypatch.setenv("MAIL_FROM", "invites@vit.edu.test")
        get_settings.cache_clear()

        inst = Institution(name="VIT Pune SMTP", code="VITSMTP", district="Pune")
        db.add(inst)
        db.flush()
        admin_headers = _inst_admin(client, db, inst, email="smtpadmin@vit.test")

        send_res = client.post(
            "/api/institute/invites/send",
            headers=admin_headers,
            json={
                "rows": [
                    {
                        "email": "realstudent@example.test",
                        "course_stream": "engineering",
                        "course_year": 2,
                        "category": "OBC",
                        "district": "Pune",
                    },
                    {
                        "email": "permfail@example.test",
                        "course_stream": "engineering",
                        "course_year": 2,
                        "category": "OPEN",
                        "district": "Pune",
                    },
                ]
            },
        )
        assert send_res.status_code == 200, send_res.text
        data = send_res.json()
        assert data["delivery_mode"] == "smtp"
        assert data["sent"] == 1
        assert data["failed"] == 1

        # Verify actual SMTP message contents
        assert len(received_messages) == 1
        _, rcpts, body_raw = received_messages[0]
        assert any("realstudent@example.test" in r for r in rcpts)
        assert "VIT Pune SMTP" in body_raw
        assert "/join/" in body_raw

        listing = client.get("/api/institute/invites", headers=admin_headers).json()
        assert listing["delivery_mode"] == "smtp"
        assert listing["smtp_configured"] is True
        assert listing["summary"]["smtp_accepted"] == 1
        assert listing["summary"]["failed"] == 1
    finally:
        srv.close()
        get_settings.cache_clear()


def test_bulk_send_80_students_partial_failures_retry_and_isolation(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.notifications import notifier as notifier_mod

    inst1 = Institution(name="VIT Bulk", code="VITB80", district="Pune")
    inst2 = Institution(name="Other College", code="OTHER02", district="Pune")
    db.add_all([inst1, inst2])
    db.flush()
    h1 = _inst_admin(client, db, inst1, email="bulk1@vit.test")
    h2 = _inst_admin(client, db, inst2, email="other@college.test")

    sent_emails: list[str] = []
    fail_once = {"student003@example.test"}
    perm_fail = {"student007@example.test"}

    class FakeBulkSmtp:
        name = "smtp"

        def send(self, email: Any) -> None:
            if email.to in perm_fail:
                raise notifier_mod.SmtpDeliveryError("Recipient refused", retryable=False)
            if email.to in fail_once:
                fail_once.remove(email.to)
                raise notifier_mod.SmtpDeliveryError("421 Temporary error", retryable=True)
            sent_emails.append(email.to)

    monkeypatch.setattr(notifier_mod, "get_notifier", lambda: FakeBulkSmtp())
    import app.institutions.invites as inv_mod

    monkeypatch.setattr(inv_mod, "get_notifier", lambda: FakeBulkSmtp())

    # Build 80-student CSV
    lines = ["email,course_stream,course_year,category,district"]
    for i in range(1, 81):
        lines.append(f"student{i:03d}@example.test,engineering,{(i % 4) + 1},OBC,Pune")
    csv_bytes = "\n".join(lines).encode("utf-8")

    prev = client.post(
        "/api/institute/invites/preview",
        headers=h1,
        files={"file": ("batch80.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert prev.status_code == 200
    assert prev.json()["ready"] == 80

    ready_rows = [
        {k: r[k] for k in ("email", "course_stream", "course_year", "category", "district")}
        for r in prev.json()["rows"]
    ]
    send = client.post("/api/institute/invites/send", headers=h1, json={"rows": ready_rows})
    assert send.status_code == 200, send.text
    sdata = send.json()
    assert sdata["batch_id"] is not None
    # 79 succeeded (including student003 after automatic temporary-failure retry!), 1 perm failed
    assert sdata["sent"] == 79
    assert sdata["failed"] == 1
    assert len(sent_emails) == 79

    # Batch progress endpoint scoped to institution
    batch_res = client.get(f"/api/institute/invites/batches/{sdata['batch_id']}", headers=h1)
    assert batch_res.status_code == 200
    assert batch_res.json()["status"] == "completed_with_errors"
    assert batch_res.json()["smtp_accepted"] == 79
    assert batch_res.json()["failed"] == 1

    # Other institution cannot access batch
    assert (
        client.get(f"/api/institute/invites/batches/{sdata['batch_id']}", headers=h2).status_code
        == 404
    )

    # Clear permanent failure and retry failed -> only 1 email sent, no duplicate rows!
    perm_fail.clear()
    retry_res = client.post("/api/institute/invites/retry-failed", headers=h1)
    assert retry_res.status_code == 200
    assert retry_res.json()["smtp_accepted"] == 1
    assert len(sent_emails) == 80

    listing = client.get("/api/institute/invites", headers=h1).json()
    assert listing["summary"]["total_invited"] == 80
    assert listing["summary"]["smtp_accepted"] == 80
    assert listing["summary"]["failed"] == 0


def test_join_idempotent_strictmode_and_error_states(client: TestClient, db: Session) -> None:
    from app.models import InstitutionInvite

    inst = Institution(name="VIT Join Test", code="VITJ01", district="Pune")
    db.add(inst)
    db.flush()
    admin_headers = _inst_admin(client, db, inst, email="joinadmin@vit.test")

    make_user(db, Role.STUDENT, "invited.student@example.test")
    make_user(db, Role.STUDENT, "other.student@example.test")

    send = client.post(
        "/api/institute/invites/send",
        headers=admin_headers,
        json={"rows": [{"email": "invited.student@example.test", "course_year": 2}]},
    )
    assert send.status_code == 200
    token = db.scalar(
        select(InstitutionInvite.token).where(
            InstitutionInvite.email == "invited.student@example.test"
        )
    )
    assert token is not None

    # Wrong email -> 403
    other_headers = {"Authorization": f"Bearer {login(client, 'other.student@example.test')}"}
    mismatch = client.post("/api/institutions/join", json={"token": token}, headers=other_headers)
    assert mismatch.status_code == 403

    # Invited student logs in and accepts -> 200
    stud_headers = {"Authorization": f"Bearer {login(client, 'invited.student@example.test')}"}
    first = client.post("/api/institutions/join", json={"token": token}, headers=stud_headers)
    assert first.status_code == 200
    assert first.json()["institution_id"] == inst.id

    # Second call by the same student -> 409 (single-use token), 1 member row
    second = client.post("/api/institutions/join", json={"token": token}, headers=stud_headers)
    assert second.status_code == 409
    members = db.scalars(
        select(InstitutionMember).where(
            InstitutionMember.institution_id == inst.id,
            InstitutionMember.member_role == "student",
        )
    ).all()
    assert len(members) == 1

    # Different student cannot reuse accepted token -> 409
    reused = client.post("/api/institutions/join", json={"token": token}, headers=other_headers)
    assert reused.status_code == 409

    # Student grants consent -> reflected on institute invites tracking
    consent_res = client.post(
        "/api/consents",
        json={"purpose": "share_institute", "granted": True},
        headers=stud_headers,
    )
    assert consent_res.status_code == 200
    listing = client.get("/api/institute/invites", headers=admin_headers).json()
    assert listing["summary"]["joined"] == 1
    assert listing["summary"]["sharing_data"] == 1
    assert listing["invitations"][0]["consent_status"] == "granted"


def test_admin_walkin_oversight_bulk_gr_ingest_and_accurate_analytics(
    client: TestClient, db: Session
) -> None:
    import zipfile

    seed_schemes(db)
    admin = make_user(db, Role.SUPER_ADMIN, "super_oversight@demo.test")
    admin_h = {"Authorization": f"Bearer {login(client, admin.email)}"}

    # 1. Super admin can view Walk-in sessions dashboard (200), cannot start citizen sessions (403)
    op_dash = client.get("/api/operator/dashboard", headers=admin_h)
    assert op_dash.status_code == 200
    assert op_dash.json()["today_total"] == 0
    assert (
        client.post(
            "/api/operator/sessions",
            json={"citizen_consent": True},
            headers=admin_h,
        ).status_code
        == 403
    )

    # 2. Bulk GR upload via ZIP archive (simulating multi-GR batch for 1000+ support)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "gr1.txt",
            (
                "GOVERNMENT RESOLUTION\nSubject: Bulk Scheme 1.\n"
                "The annual family income must not exceed Rs. 5,00,000.\n"
            ),
        )
        zf.writestr(
            "gr2.txt",
            (
                "GOVERNMENT RESOLUTION\nSubject: Bulk Scheme 2.\n"
                "The student must belong to the OBC category.\n"
            ),
        )
    buf.seek(0)
    bulk = client.post(
        "/api/ingest/bulk",
        headers=admin_h,
        files={"files": ("batch.zip", buf, "application/zip")},
        data={"synthetic": "true"},
    )
    assert bulk.status_code == 201, bulk.text
    assert bulk.json()["queued"] == 2
    assert bulk.json()["failed"] == 0

    # 3. Analytics returns accurate real_published / open_review_tasks counts
    ana = client.get("/api/admin/analytics", headers=admin_h).json()
    assert ana["open_review_tasks"] >= 2
    assert "real_published" in ana
    assert "synthetic_published" in ana


def test_real_smtp_is_required_only_in_production() -> None:
    """Mock mode (CLAUDE.md rule 7): invitations and join codes go to the console notifier
    in development, demo and tests; only production refuses to run without real SMTP."""
    from app.core.config import get_settings
    from app.notifications.notifier import SmtpConfigError, smtp_required, validate_smtp_config

    base = get_settings()
    for env, required in (("test", False), ("development", False), ("production", True)):
        cfg = base.model_copy(update={"app_env": env, "notifier": "console"})
        assert smtp_required(cfg) is required, env
        if required:
            with pytest.raises(SmtpConfigError):
                validate_smtp_config(cfg, require_smtp=smtp_required(cfg))
        else:
            validate_smtp_config(cfg, require_smtp=smtp_required(cfg))  # no error


def test_admin_delete_user_and_college_and_operator_login_retired(
    client: TestClient, db: Session
) -> None:
    admin = make_user(db, Role.SUPER_ADMIN, "del_admin@example.test")
    student = make_user(db, Role.STUDENT, "del_student@example.test")
    op = make_user(db, Role.OPERATOR, "retired_op@example.test")
    admin_h = auth_header(login(client, admin.email))

    # 1. Operator login is retired (403 role_retired) and cannot be created via admin
    from tests.conftest import TEST_PASSWORD

    r_op = client.post(
        "/api/auth/login",
        json={"email": op.email, "password": TEST_PASSWORD},
    )
    assert r_op.status_code == 403
    assert r_op.json()["detail"] == "role_retired"

    r_create_op = client.post(
        "/api/admin/users",
        headers=admin_h,
        json={
            "email": "newop@example.test",
            "full_name": "New Op",
            "password": TEST_PASSWORD,
            "role": "operator",
            "preferred_language": "en",
        },
    )
    assert r_create_op.status_code == 422

    # 2. Admin cannot delete self, but can delete student
    assert client.delete(f"/api/admin/users/{admin.id}", headers=admin_h).status_code == 400
    assert client.delete(f"/api/admin/users/{student.id}", headers=admin_h).status_code == 204
    users_after = client.get("/api/admin/users", headers=admin_h).json()
    assert all(u["id"] != student.id for u in users_after)

    # 3. Admin can create and delete a college
    c = client.post(
        "/api/admin/institutions",
        headers=admin_h,
        json={"name": "Removable College", "code": "RMV01", "district": "Pune"},
    )
    assert c.status_code == 201
    cid = c.json()["id"]
    assert client.delete(f"/api/admin/institutions/{cid}", headers=admin_h).status_code == 204
    assert all(
        inst["id"] != cid for inst in client.get("/api/admin/institutions", headers=admin_h).json()
    )

    # 4. Admin can delete a scheme
    from app.models import Scheme, SchemeVersion

    sch = Scheme(scheme_id="del_test_scheme")
    db.add(sch)
    db.flush()
    db.add(
        SchemeVersion(
            scheme_pk=sch.id,
            version=1,
            status="published",
            dsl={
                "scheme_id": "del_test_scheme",
                "version": 1,
                "name": {"en": "Deletable Scheme"},
                "benefit": {"description": {"en": "Test"}},
                "synthetic": True,
                "criteria": {"id": "r1", "field": "course_level", "op": "in", "value": ["ug"]},
                "required_documents": [],
            },
        )
    )
    db.commit()
    assert client.delete("/api/admin/schemes/del_test_scheme", headers=admin_h).status_code == 204
    assert all(s["scheme_id"] != "del_test_scheme" for s in client.get("/api/schemes").json())
