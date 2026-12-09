"""Notification settings and history (SPEC F16). Any logged-in user.

GET   /api/notifications/prefs     which email types I opted into (+ consent & email state)
PUT   /api/notifications/prefs     set them
PATCH /api/notifications/email     update the email address that receives notifications
GET   /api/notifications           emails sent to me (subject, recipient, status, timestamp)
POST  /api/notifications/report    email me my pre-check summary now (students)
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.applications.service import list_applications
from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.models import NOTIFICATION_KINDS, Notification, NotificationPref, Role, User
from app.notifications.notifier import is_valid_email
from app.notifications.service import has_consent, notify, opted_in
from app.results.service import student_results

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

STATUS_TEXT = {
    "ELIGIBLE": "eligible",
    "ELIGIBLE_BUT_DOCUMENT_ISSUES": "eligible, documents need fixing",
    "NOT_ELIGIBLE": "not eligible",
    "CANNOT_DECIDE": "cannot decide yet",
}


class Prefs(BaseModel):
    kinds: list[str]
    consent: bool = False  # the "notifications" consent (set on the consent screen)
    available: list[str] = list(NOTIFICATION_KINDS)
    email: str = ""
    delivery_mode: str = "console"
    smtp_configured: bool = False


class EmailIn(BaseModel):
    email: str


@router.get("/prefs", response_model=Prefs)
def get_prefs(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Prefs:
    settings = get_settings()
    return Prefs(
        kinds=sorted(opted_in(db, user.id)),
        consent=has_consent(db, user.id),
        email=user.email,
        delivery_mode=settings.notifier,
        smtp_configured=settings.notifier == "smtp" and bool(settings.smtp_host),
    )


@router.put("/prefs", response_model=Prefs)
def set_prefs(
    body: Prefs, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Prefs:
    unknown = set(body.kinds) - set(NOTIFICATION_KINDS)
    if unknown:
        raise HTTPException(422, {"code": "unknown_kind", "kinds": sorted(unknown)})
    db.execute(delete(NotificationPref).where(NotificationPref.user_id == user.id))
    for kind in sorted(set(body.kinds)):
        db.add(NotificationPref(user_id=user.id, kind=kind))
    db.commit()
    return get_prefs(user, db)


@router.patch("/email", response_model=Prefs)
def update_email(
    body: EmailIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Prefs:
    cleaned = body.email.strip().lower()
    if not is_valid_email(cleaned):
        raise HTTPException(422, {"code": "invalid_email"})
    existing = db.scalar(select(User).where(User.email == cleaned, User.id != user.id))
    if existing is not None:
        raise HTTPException(409, {"code": "email_taken"})
    user.email = cleaned
    record(db, "user.email_update", actor_user_id=user.id, request=request)
    db.commit()
    return get_prefs(user, db)


class SentOut(BaseModel):
    kind: str
    subject: str
    status: str
    channel: str
    recipient: str | None = None
    error: str | None = None
    created_at: str


@router.get("", response_model=list[SentOut])
def history(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SentOut]:
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.id.desc())
        .limit(50)
    )
    return [
        SentOut(
            kind=n.kind,
            subject=n.subject,
            status=n.status,
            channel=n.channel,
            recipient=n.recipient or user.email,
            error=n.error,
            created_at=n.created_at.isoformat(),
        )
        for n in rows
    ]


class SendResult(BaseModel):
    result: str  # sent | console_only | failed | no_consent


@router.post("/report", response_model=SendResult)
def email_report(
    user: User = Depends(require_roles(Role.STUDENT)), db: Session = Depends(get_db)
) -> SendResult:
    res = student_results(db, user.id)
    apps = list_applications(db, user.id)
    lang = user.preferred_language

    def name_of(item: Any) -> str:
        return str(getattr(item.scheme_name, lang, None) or item.scheme_name.en)

    eligible_auto = [
        r
        for r in res.results
        if r.status == "ELIGIBLE" and not r.unmapped_conditions and not r.unverified_rules
    ]
    eligible_manual = [
        r
        for r in res.results
        if (r.status == "ELIGIBLE" and (r.unmapped_conditions or r.unverified_rules))
        or r.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    ]
    need_info = [r for r in res.results if r.status == "CANNOT_DECIDE"]
    not_eligible = [r for r in res.results if r.status == "NOT_ELIGIBLE"]

    summary_items = [
        f"Eligible: {len(eligible_auto)}",
        f"Eligible (manual check or document fix needed): {len(eligible_manual)}",
        f"Need more information: {len(need_info)}",
        f"Not eligible: {len(not_eligible)}",
        f"Benefit total (amounts from the GR): Rs. {int(res.benefit.total_verified):,}",
    ]

    scheme_items: list[str] = []
    for r in (eligible_auto + eligible_manual)[:20]:
        amt = (
            f"Rs. {int(r.benefit_amount):,}"
            if r.benefit_amount is not None
            else "Amount not confirmed from the GR"
        )
        note = (
            " [one thing to check yourself]" if r.unmapped_conditions or r.unverified_rules else ""
        )
        scheme_items.append(f"{name_of(r)}: {STATUS_TEXT[r.status]} ({amt}){note}")

    doc_ok = sorted(
        {
            c.type.replace("_", " ")
            for r in res.results
            for c in r.document_checks
            if c.status == "ok"
        }
    )
    doc_missing = sorted(
        {
            c.type.replace("_", " ")
            for r in res.results
            for c in r.document_checks
            if c.mandatory and c.status in ("missing", "invalid", "not_provided")
        }
    )
    doc_items = [
        f"Confirmed & valid documents: {', '.join(doc_ok) if doc_ok else 'None yet'}",
        f"Missing or needing attention: {', '.join(doc_missing) if doc_missing else 'None'}",
    ]

    app_items = (
        [
            f"{a.scheme_id}: local={a.stage}, official_portal={a.government_status}"
            + (f" (ref: {a.official_reference})" if a.official_reference else "")
            for a in apps
        ]
        if apps
        else ["No applications started yet."]
    )

    all_scheme_lines = "\n".join(f"- {name_of(r)}: {STATUS_TEXT[r.status]}" for r in res.results)
    plain_lines = (
        "\n".join(summary_items)
        + "\n\nDocument Readiness:\n"
        + "\n".join(f"- {d}" for d in doc_items)
        + "\n\nApplication Preparation Status:\n"
        + "\n".join(f"- {a}" for a in app_items)
        + "\n\nSchemes:\n"
        + all_scheme_lines
    )
    html_sections = [
        ("Eligibility Summary", summary_items),
        ("Eligible & Manual-Review Schemes", scheme_items or ["None yet."]),
        ("Document Readiness", doc_items),
        ("Application Preparation Status", app_items),
    ]
    result = notify(db, user, "report", {"lines": plain_lines}, html_sections=html_sections)
    db.commit()
    return SendResult(result=result)
