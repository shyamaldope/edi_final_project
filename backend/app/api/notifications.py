"""Notification settings and history (SPEC F16). Any logged-in user.

GET /api/notifications/prefs     which email types I opted into (+ consent state)
PUT /api/notifications/prefs     set them
GET /api/notifications           emails sent to me (subject + date only)
POST /api/notifications/report   email me my pre-check summary now (students)
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.models import NOTIFICATION_KINDS, Notification, NotificationPref, Role, User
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


@router.get("/prefs", response_model=Prefs)
def get_prefs(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Prefs:
    return Prefs(kinds=sorted(opted_in(db, user.id)), consent=has_consent(db, user.id))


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


class SentOut(BaseModel):
    kind: str
    subject: str
    status: str
    channel: str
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
            created_at=n.created_at.isoformat(),
        )  # fmt: skip
        for n in rows
    ]


class SendResult(BaseModel):
    result: str  # sent | failed | no_consent


@router.post("/report", response_model=SendResult)
def email_report(
    user: User = Depends(require_roles(Role.STUDENT)), db: Session = Depends(get_db)
) -> SendResult:
    res = student_results(db, user.id)
    lang = user.preferred_language
    lines = "\n".join(
        f"- {getattr(r.scheme_name, lang, None) or r.scheme_name.en}: {STATUS_TEXT[r.status]}"
        for r in res.results
    )
    result = notify(db, user, "report", {"lines": lines})
    db.commit()
    return SendResult(result=result)
