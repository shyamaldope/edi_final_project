"""Walk-in citizen sessions for CSC / Aaple Sarkar Seva Kendra operators (SPEC F14).

A session is a TEMPORARY student account that only the operator who started it can
use (no password anyone knows; it cannot log in). The operator uploads the citizen's
documents, shows the results and prints the checklist (the readiness PDF).

The citizen's data is deleted when the session ends: by the operator ("End session"),
or at the latest after OPERATOR_SESSION_MINUTES by the purge job. Deleting the user
removes documents, fields, answers and snapshots (database cascade); the encrypted
files are removed first.
"""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.documents.pipeline import delete_document
from app.models import Consent, Document, OperatorSession, Role, User


class SessionError(Exception):
    """not_found | ended | expired"""


def start_session(db: Session, operator: User, language: str = "mr") -> OperatorSession:
    token = secrets.token_hex(8)
    citizen = User(
        email=f"walkin-{token}@operator.local",
        full_name="Walk-in citizen",
        password_hash=hash_password(secrets.token_urlsafe(32)),  # nobody knows it
        role=Role.STUDENT,
        preferred_language=language,
    )
    db.add(citizen)
    db.flush()
    # The operator confirmed that the citizen agreed (asked in person) to the check.
    db.add(Consent(user_id=citizen.id, purpose="check", granted=True, text_version="operator-v1"))
    minutes = get_settings().operator_session_minutes
    session = OperatorSession(
        operator_id=operator.id,
        citizen_user_id=citizen.id,
        expires_at=datetime.now(UTC) + timedelta(minutes=minutes),
    )
    db.add(session)
    db.flush()
    return session


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite drops the zone


def active_session(db: Session, operator: User, session_id: int) -> tuple[OperatorSession, User]:
    session = db.get(OperatorSession, session_id)
    if session is None or session.operator_id != operator.id:
        raise SessionError("not_found")
    if session.ended_at is not None or session.citizen_user_id is None:
        raise SessionError("ended")
    if _aware(session.expires_at) <= datetime.now(UTC):
        end_session(db, session)
        raise SessionError("expired")
    citizen = db.get(User, session.citizen_user_id)
    if citizen is None:
        raise SessionError("ended")
    return session, citizen


def end_session(db: Session, session: OperatorSession) -> None:
    """Delete the citizen's files and account; keep the session row (no personal data)."""
    if session.citizen_user_id is not None:
        for doc in db.scalars(select(Document).where(Document.user_id == session.citizen_user_id)):
            delete_document(db, doc)
        db.flush()  # documents first, so the user delete below does not touch them again
        db.expire_all()
        citizen = db.get(User, session.citizen_user_id)
        if citizen is not None:
            db.delete(citizen)
        session.citizen_user_id = None
    session.ended_at = datetime.now(UTC)
    db.flush()


def purge_expired_sessions(db: Session, now: datetime | None = None) -> int:
    """Scheduled job: end every session past its expiry time."""
    now = now or datetime.now(UTC)
    open_sessions = db.scalars(select(OperatorSession).where(OperatorSession.ended_at.is_(None)))
    ended = 0
    for session in list(open_sessions):
        if _aware(session.expires_at) <= now:
            end_session(db, session)
            ended += 1
    return ended
