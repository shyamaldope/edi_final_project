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

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.documents.pipeline import delete_document
from app.models import ApplicationRecord, Consent, Document, OperatorSession, Role, User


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
    db.add(Consent(user_id=citizen.id, purpose="check", granted=True, text_version="operator-v2"))
    minutes = get_settings().operator_session_minutes
    session = OperatorSession(
        operator_id=operator.id,
        citizen_user_id=citizen.id,
        expires_at=datetime.now(UTC) + timedelta(minutes=minutes),
    )
    db.add(session)
    db.flush()
    return session


def assistance_id(session: OperatorSession) -> str:
    """Human-readable Citizen Assistance ID derived deterministically from the session."""
    created = _aware(session.created_at) if session.created_at else datetime.now(UTC)
    return f"CSC-{created.strftime('%Y%m%d')}-{session.id:04d}"


def minutes_remaining(session: OperatorSession, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    seconds = (_aware(session.expires_at) - now).total_seconds()
    return max(0, int(seconds // 60))


def session_summary(
    db: Session, session: OperatorSession, now: datetime | None = None
) -> dict[str, object]:
    """Build API summary fields for an active operator session."""
    docs_count = 0
    lang = "mr"
    if session.citizen_user_id is not None:
        docs_count = int(
            db.scalar(
                select(func.count(Document.id)).where(Document.user_id == session.citizen_user_id)
            )
            or 0
        )
        citizen = db.get(User, session.citizen_user_id)
        if citizen is not None:
            lang = citizen.preferred_language
    return {
        "id": session.id,
        "assistance_id": assistance_id(session),
        "created_at": _aware(session.created_at) if session.created_at else datetime.now(UTC),
        "expires_at": _aware(session.expires_at),
        "minutes_remaining": minutes_remaining(session, now),
        "language": lang,
        "documents_count": docs_count,
    }


def operator_dashboard(
    db: Session, operator: User, now: datetime | None = None
) -> dict[str, object]:
    """Today's assistance statistics and active open sessions for one operator."""
    now = now or datetime.now(UTC)
    stmt = select(OperatorSession).order_by(OperatorSession.id.desc())
    if operator.role != Role.SUPER_ADMIN:
        stmt = stmt.where(OperatorSession.operator_id == operator.id)
    rows = list(db.scalars(stmt))
    cleaned = False
    for s in rows:
        if s.ended_at is None and _aware(s.expires_at) <= now:
            end_session(db, s)
            cleaned = True
    if cleaned:
        db.flush()

    today = now.date()
    today_rows = [
        s for s in rows if (_aware(s.created_at) if s.created_at else now).date() == today
    ]
    active = [s for s in rows if s.ended_at is None]
    active_citizen_ids = [s.citizen_user_id for s in active if s.citizen_user_id is not None]
    apps_prepared = (
        int(
            db.scalar(
                select(func.count(ApplicationRecord.id)).where(
                    ApplicationRecord.user_id.in_(active_citizen_ids)
                )
            )
            or 0
        )
        if active_citizen_ids
        else 0
    )
    return {
        "today_total": len(today_rows),
        "today_active": len(active),
        "today_completed": sum(1 for s in today_rows if s.ended_at is not None),
        "applications_prepared": apps_prepared,
        "submission_integration_available": False,
        "session_ttl_minutes": get_settings().operator_session_minutes,
        "active_sessions": [session_summary(db, s, now) for s in active],
    }


def extend_session(session: OperatorSession, now: datetime | None = None) -> bool:
    """Extend an active session by 30 minutes, capped at 120 minutes from creation."""
    now = now or datetime.now(UTC)
    created = _aware(session.created_at) if session.created_at else now
    max_expiry = created + timedelta(minutes=120)
    current_exp = _aware(session.expires_at)
    if current_exp >= max_expiry - timedelta(seconds=5):
        return False
    session.expires_at = min(current_exp + timedelta(minutes=30), max_expiry)
    return True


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
