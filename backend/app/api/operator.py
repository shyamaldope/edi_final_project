"""CSC operator mode API (SPEC F14). Operators only; each session belongs to the
operator who started it.

  POST   /api/operator/sessions                     start (citizen agreed in person)
  GET    /api/operator/sessions                     my open sessions
  POST   /api/operator/sessions/{id}/documents      upload a citizen document
  GET    /api/operator/sessions/{id}/documents      list them
  GET    /api/operator/sessions/{id}/results        rule-engine results + roadmap
  GET    /api/operator/sessions/{id}/checklist.pdf  printable checklist (readiness report)
  DELETE /api/operator/sessions/{id}                end: delete ALL the citizen's data
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.documents import DocumentOut, document_out, store_upload
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.jobs.tasks import process_document_task
from app.models import Document, OperatorSession, Role, User
from app.operator.service import SessionError, active_session, end_session, start_session
from app.results.report import build_report
from app.results.service import StudentResults, student_results

router = APIRouter(prefix="/api/operator", tags=["operator"])
operator = require_roles(Role.OPERATOR)


class StartRequest(BaseModel):
    citizen_consent: bool  # the operator asked the citizen and they agreed
    language: str = "mr"


class SessionOut(BaseModel):
    id: int
    expires_at: datetime


def _session(db: Session, user: User, session_id: int) -> tuple[OperatorSession, User]:
    try:
        return active_session(db, user, session_id)
    except SessionError as exc:
        db.commit()  # an expired session was just deleted
        raise HTTPException(404 if str(exc) == "not_found" else 410, str(exc)) from exc


@router.post("/sessions", response_model=SessionOut, status_code=201)
def start(
    body: StartRequest,
    request: Request,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> SessionOut:
    if not body.citizen_consent:
        raise HTTPException(422, {"code": "consent_required"})
    lang = body.language if body.language in ("en", "mr", "hi") else "mr"
    session = start_session(db, user, lang)
    record(db, "operator.session_start", actor_user_id=user.id,
           target=f"operator_session:{session.id}", request=request)  # fmt: skip
    db.commit()
    return SessionOut(id=session.id, expires_at=session.expires_at)


@router.get("/sessions", response_model=list[SessionOut])
def my_sessions(user: User = Depends(operator), db: Session = Depends(get_db)) -> list[SessionOut]:
    rows = db.scalars(
        select(OperatorSession).where(
            OperatorSession.operator_id == user.id, OperatorSession.ended_at.is_(None)
        )
    )
    now = datetime.now(UTC)
    return [
        SessionOut(id=s.id, expires_at=s.expires_at)
        for s in rows
        if (s.expires_at if s.expires_at.tzinfo else s.expires_at.replace(tzinfo=UTC)) > now
    ]


@router.post("/sessions/{session_id}/documents", response_model=DocumentOut, status_code=201)
async def upload(
    session_id: int,
    file: UploadFile = File(...),
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> DocumentOut:
    _, citizen = _session(db, user, session_id)
    doc = store_upload(db, citizen.id, await file.read(), file.filename, "upload")
    db.commit()
    process_document_task.delay(doc.id)  # local mode: runs now
    db.refresh(doc)
    return document_out(doc)


@router.get("/sessions/{session_id}/documents", response_model=list[DocumentOut])
def documents(
    session_id: int, user: User = Depends(operator), db: Session = Depends(get_db)
) -> list[DocumentOut]:
    _, citizen = _session(db, user, session_id)
    docs = db.scalars(select(Document).where(Document.user_id == citizen.id).order_by(Document.id))
    return [document_out(d) for d in docs]


@router.get("/sessions/{session_id}/results", response_model=StudentResults)
def results(
    session_id: int, user: User = Depends(operator), db: Session = Depends(get_db)
) -> StudentResults:
    _, citizen = _session(db, user, session_id)
    return student_results(db, citizen.id)


@router.get("/sessions/{session_id}/checklist.pdf")
def checklist(
    session_id: int, lang: str = "en", user: User = Depends(operator), db: Session = Depends(get_db)
) -> Response:
    _, citizen = _session(db, user, session_id)
    pdf = build_report(
        student_results(db, citizen.id),
        "Walk-in citizen",
        lang if lang in ("en", "mr", "hi") else "en",
    )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="checklist.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/sessions/{session_id}", status_code=204)
def end(
    session_id: int, request: Request, user: User = Depends(operator), db: Session = Depends(get_db)
) -> Response:
    session, _ = _session(db, user, session_id)
    end_session(db, session)
    record(db, "operator.session_end", actor_user_id=user.id,
           target=f"operator_session:{session_id}", request=request)  # fmt: skip
    db.commit()
    return Response(status_code=204)
