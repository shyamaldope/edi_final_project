"""Sending notifications with consent, opt-in and de-duplication (SPEC F16, §9).

`notify()` sends ONE email only if:
  1. the user gave the "notifications" consent,
  2. the user opted into this kind (except "report", which the user asks for directly),
  3. no email with the same `dedupe_key` was sent before (no repeated reminders),
  4. the user's email address is valid.
Every send (or failure) is recorded in `notifications` (subject, recipient, status, error;
never the body). Texts are in the user's language (en/mr/hi), always with the disclaimer.
"""

import html
import logging
import smtplib
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Consent, Notification, NotificationPref, User
from app.notifications.notifier import Notifier, get_notifier, is_valid_email, safe_email
from app.results.service import DISCLAIMER, student_results
from app.schemes.versioning import published_versions

logger = logging.getLogger(__name__)

TEXT: dict[str, dict[str, tuple[str, str]]] = {
    "report": {
        "en": ("Your scholarship pre-check summary", "Your pre-check results:\n{lines}"),
        "mr": ("तुमच्या शिष्यवृत्ती पूर्व-तपासणीचा सारांश", "तुमचे पूर्व-तपासणी निकाल:\n{lines}"),
        "hi": ("आपकी छात्रवृत्ति पूर्व-जाँच का सारांश", "आपके पूर्व-जाँच परिणाम:\n{lines}"),
    },
    "reminders": {
        "en": ("Reminder: {problem}", "Please fix this before you apply: {problem}."),
        "mr": ("आठवण: {problem}", "अर्ज करण्यापूर्वी हे दुरुस्त करा: {problem}."),
        "hi": ("अनुस्मारक: {problem}", "आवेदन से पहले इसे ठीक करें: {problem}।"),
    },
    "deadlines": {
        "en": ("Deadline soon: {scheme}", "The application window for {scheme} ends on {end}."),
        "mr": ("मुदत जवळ: {scheme}", "{scheme} साठी अर्जाची मुदत {end} रोजी संपते."),
        "hi": ("अंतिम तिथि नज़दीक: {scheme}", "{scheme} के लिए आवेदन की अंतिम तिथि {end} है।"),
    },
    "scheme_updates": {
        "en": ("Scheme update: {scheme}", "{scheme} was added or updated and matches your profile."),  # noqa: E501
        "mr": ("योजना अद्ययावत: {scheme}", "{scheme} नवीन/बदललेली आहे आणि तुमच्या माहितीशी जुळते."),
        "hi": ("योजना अपडेट: {scheme}", "{scheme} नई/बदली गई है और आपकी जानकारी से मेल खाती है।"),
    },
    "institute": {
        "en": ("Your college: please fix your documents", "{institution} asks you to fix: {problems}."),  # noqa: E501
        "mr": ("तुमचे महाविद्यालय: कागदपत्रे दुरुस्त करा", "{institution} विनंती करते: {problems} दुरुस्त करा."),
        "hi": ("आपका कॉलेज: दस्तावेज़ ठीक करें", "{institution} का अनुरोध: {problems} ठीक करें।"),
    },
}  # fmt: skip
FOOTER = (
    "\n\n{disclaimer}\nOpen the app to see the details. You can turn these emails off in the app."
)
ELIGIBLE_ISH = ("ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES")


def has_consent(db: Session, user_id: int) -> bool:
    row = db.scalar(
        select(Consent)
        .where(
            Consent.user_id == user_id,
            Consent.purpose == "notifications",
            Consent.revoked_at.is_(None),
        )
        .order_by(Consent.id.desc())
    )
    return bool(row and row.granted)


def opted_in(db: Session, user_id: int) -> set[str]:
    return set(db.scalars(select(NotificationPref.kind).where(NotificationPref.user_id == user_id)))


def render_html_email(
    subject: str, body_text: str, sections: list[tuple[str, list[str]]] | None = None
) -> str:
    """Clean, readable HTML email template with escaped values and mandatory disclaimer."""
    sec_html = ""
    if sections:
        blocks = []
        for heading, items in sections:
            if not items:
                continue
            li = "".join(f"<li style='margin:4px 0;'>{html.escape(item)}</li>" for item in items)
            blocks.append(
                f"<h3 style='margin:16px 0 6px;font-size:15px;color:#0f172a;'>"
                f"{html.escape(heading)}</h3>"
                f"<ul style='margin:0;padding-left:20px;color:#334155;'>{li}</ul>"
            )
        sec_html = "".join(blocks)
    else:
        paras = "".join(
            f"<p style='margin:8px 0;color:#334155;'>{html.escape(ln)}</p>"
            for ln in body_text.splitlines()
            if ln.strip()
        )
        sec_html = paras

    return (
        "<!doctype html><html><body style='font-family:Segoe UI,Arial,sans-serif;"
        "background:#f8fafc;padding:24px;color:#0f172a;'>"
        "<div style='max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;"
        "border-radius:10px;padding:24px;'>"
        f"<p style='margin:0 0 6px;font-size:12px;color:#64748b;text-transform:uppercase;'>"
        f"ClearElig</p>"
        f"<h2 style='margin:0 0 16px;font-size:20px;color:#0f172a;'>{html.escape(subject)}</h2>"
        f"{sec_html}"
        "<hr style='margin:20px 0;border:none;border-top:1px solid #e2e8f0;'/>"
        f"<p style='margin:0;font-size:12px;color:#64748b;'>{html.escape(DISCLAIMER)}</p>"
        "<p style='margin:6px 0 0;font-size:12px;color:#64748b;'>"
        "Open ClearElig to review your documents and preferences.</p>"
        "</div></body></html>"
    )


def text_for(kind: str, lang: str, **values: object) -> tuple[str, str]:
    subject, body = TEXT[kind].get(lang) or TEXT[kind]["en"]
    return subject.format(**values), body.format(**values) + FOOTER.format(disclaimer=DISCLAIMER)


def notify(
    db: Session,
    user: User,
    kind: str,
    values: dict[str, Any],
    dedupe_key: str | None = None,
    notifier: Notifier | None = None,
    html_sections: list[tuple[str, list[str]]] | None = None,
) -> str:
    """Send one email. Returns "sent", "failed" or why it was skipped."""
    if not has_consent(db, user.id):
        return "no_consent"
    if kind != "report" and kind not in opted_in(db, user.id):
        return "not_opted_in"
    if dedupe_key and db.scalar(
        select(Notification.id).where(Notification.dedupe_key == dedupe_key)
    ):
        return "duplicate"
    subject, body = text_for(kind, user.preferred_language, **values)
    html_body = render_html_email(subject, body, html_sections)
    notifier = notifier or get_notifier()
    status = "console_only" if notifier.name == "console" else "sent"
    err: str | None = None
    if not is_valid_email(user.email):
        status = "failed"
        err = "invalid_email"
    else:
        try:
            notifier.send(safe_email(user.email, subject, body, html_body=html_body))
        except (OSError, smtplib.SMTPException, ValueError) as exc:
            status = "failed"
            err = type(exc).__name__[:180]
            logger.warning("Email delivery failed kind=%s err=%s", kind, err)
    db.add(
        Notification(
            user_id=user.id,
            kind=kind,
            channel=notifier.name,
            subject=subject[:300],
            status=status,
            recipient=user.email[:320],
            error=err,
            dedupe_key=dedupe_key if status in ("sent", "console_only") else None,
        )
    )
    db.flush()
    return status


# ------------------------------------------------------------------ scheduled jobs


def _problem_text(code: str, document: str | None) -> str:
    return f"{code.replace('_', ' ')} ({(document or '').replace('_', ' ')})".replace(" ()", "")


def run_student_jobs(
    db: Session, today: date, notifier: Notifier | None = None, deadline_days: int = 14
) -> dict[str, int]:
    """Daily job: reminders (wrong FY / expired documents), deadlines, scheme updates.

    Only for students with the notifications consent; `notify` checks the opt-in."""
    sent: dict[str, int] = {"reminders": 0, "deadlines": 0, "scheme_updates": 0}
    consented = db.scalars(
        select(Consent.user_id).where(
            Consent.purpose == "notifications",
            Consent.granted.is_(True),
            Consent.revoked_at.is_(None),
        )
    ).all()
    recent = {
        row.scheme.scheme_id: row.version
        for row in published_versions(db)
        if row.published_at and row.published_at.date() >= today - timedelta(days=7)
    }
    for user_id in consented:
        user = db.get(User, user_id)
        if user is None or not opted_in(db, user_id):
            continue
        res = student_results(db, user_id, today)
        for item in res.roadmap:
            if item.code in ("wrong_financial_year", "expired") and not item.done:
                key = f"reminders:{user_id}:{item.key}:{today.year}"
                problem = _problem_text(item.code, item.document_type)
                if notify(db, user, "reminders", {"problem": problem}, key, notifier) in (
                    "sent",
                    "console_only",
                ):
                    sent["reminders"] += 1
        for r in res.results:
            if r.status not in ELIGIBLE_ISH:
                continue
            name = getattr(r.scheme_name, user.preferred_language, None) or r.scheme_name.en
            end = _window_end(db, r.scheme_id)
            if end and today <= end <= today + timedelta(days=deadline_days):
                key = f"deadlines:{user_id}:{r.scheme_id}:{end}"
                values = {"scheme": name, "end": end.isoformat()}
                if notify(db, user, "deadlines", values, key, notifier) in (
                    "sent",
                    "console_only",
                ):
                    sent["deadlines"] += 1
            if r.scheme_id in recent:
                key = f"scheme_updates:{user_id}:{r.scheme_id}:v{recent[r.scheme_id]}"
                if notify(db, user, "scheme_updates", {"scheme": name}, key, notifier) in (
                    "sent",
                    "console_only",
                ):
                    sent["scheme_updates"] += 1
    return sent


def _window_end(db: Session, scheme_id: str) -> date | None:
    for row in published_versions(db):
        if row.scheme.scheme_id == scheme_id:
            end = (row.dsl.get("application_window") or {}).get("end")
            try:
                return date.fromisoformat(end) if isinstance(end, str) else None
            except ValueError:
                return None  # e.g. TODO_VERIFY_FROM_GR
    return None
