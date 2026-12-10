"""CSC operator mode API (SPEC F14): Assisted Eligibility Checking Workflow.
Operators only; each session belongs to the operator who started it.

  GET    /api/operator/dashboard                        today's stats + active sessions
  POST   /api/operator/sessions                         start (citizen agreed in person)
  GET    /api/operator/sessions                         my open sessions
  GET    /api/operator/sessions/{id}/profile-form       citizen profile questions
  PUT    /api/operator/sessions/{id}/profile-answers    save citizen basic profile
  POST   /api/operator/sessions/{id}/documents          upload a citizen document
  GET    /api/operator/sessions/{id}/documents          list them
  GET    /api/operator/sessions/{id}/results            rule-engine results + roadmap
  GET    /api/operator/sessions/{id}/checklist.pdf      printable pre-check summary PDF
  DELETE /api/operator/sessions/{id}                    end: delete ALL the citizen's data
"""

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.applications import Action, ActionResult, _download, _fail, perform_application_action
from app.api.documents import (
    DocumentOut,
    FieldAdd,
    FieldEdit,
    add_field_for_user,
    confirm_document_for_user,
    document_out,
    edit_field_for_user,
    own_document,
    store_upload,
)
from app.applications import service as app_service
from app.applications.service import ApplicationSummary, WorkflowError, Workspace
from app.applications.sheet import SHEET_LANGS, build_application_pack, build_sheet
from app.consistency.checker import ConsistencyReport
from app.consistency.service import user_report
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.documents.pipeline import delete_document
from app.jobs.tasks import process_document_task
from app.models import Document, OperatorSession, Role, User
from app.operator.service import (
    SessionError,
    active_session,
    assistance_id,
    end_session,
    extend_session,
    operator_dashboard,
    session_summary,
    start_session,
)
from app.profile.onboarding import ProfileForm, profile_form, save_profile_answers
from app.results.report import build_report
from app.results.service import StudentResults, student_results

router = APIRouter(prefix="/api/operator", tags=["operator"])
operator = require_roles(Role.OPERATOR)
operator_or_admin = require_roles(Role.OPERATOR, Role.SUPER_ADMIN)


class StartRequest(BaseModel):
    citizen_consent: bool  # the operator asked the citizen and they agreed
    language: str = "mr"


class SessionOut(BaseModel):
    id: int
    assistance_id: str
    created_at: datetime
    expires_at: datetime
    minutes_remaining: int
    language: str
    documents_count: int


class OperatorDashboardOut(BaseModel):
    today_total: int
    today_active: int
    today_completed: int
    applications_prepared: int = 0
    submission_integration_available: bool = False
    session_ttl_minutes: int
    active_sessions: list[SessionOut]


def _session(db: Session, user: User, session_id: int) -> tuple[OperatorSession, User]:
    try:
        return active_session(db, user, session_id)
    except SessionError as exc:
        db.commit()  # an expired session was just deleted
        raise HTTPException(404 if str(exc) == "not_found" else 410, str(exc)) from exc


@router.get("/dashboard", response_model=OperatorDashboardOut)
def dashboard(
    user: User = Depends(operator_or_admin), db: Session = Depends(get_db)
) -> OperatorDashboardOut:
    data = operator_dashboard(db, user)
    db.commit()
    return OperatorDashboardOut.model_validate(data)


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
    return SessionOut.model_validate(session_summary(db, session))


@router.get("/sessions", response_model=list[SessionOut])
def my_sessions(user: User = Depends(operator), db: Session = Depends(get_db)) -> list[SessionOut]:
    data = operator_dashboard(db, user)
    db.commit()
    return [SessionOut.model_validate(s) for s in data["active_sessions"]]  # type: ignore[attr-defined]


@router.get("/sessions/{session_id}/profile-form", response_model=ProfileForm)
def get_session_profile_form(
    session_id: int, user: User = Depends(operator), db: Session = Depends(get_db)
) -> ProfileForm:
    _, citizen = _session(db, user, session_id)
    return profile_form(db, citizen.id)


@router.put("/sessions/{session_id}/profile-answers", response_model=dict[str, Any])
def put_session_profile_answers(
    session_id: int,
    body: dict[str, Any],
    section: str | None = None,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _, citizen = _session(db, user, session_id)
    return save_profile_answers(db, citizen.id, body, section)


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


@router.patch(
    "/sessions/{session_id}/documents/{doc_id}/fields/{field_id}", response_model=DocumentOut
)
def session_edit_field(
    session_id: int,
    doc_id: int,
    field_id: int,
    body: FieldEdit,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> DocumentOut:
    _, citizen = _session(db, user, session_id)
    return edit_field_for_user(db, citizen, doc_id, field_id, body)


@router.post("/sessions/{session_id}/documents/{doc_id}/fields", response_model=DocumentOut)
def session_add_field(
    session_id: int,
    doc_id: int,
    body: FieldAdd,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> DocumentOut:
    _, citizen = _session(db, user, session_id)
    return add_field_for_user(db, citizen, doc_id, body)


@router.post("/sessions/{session_id}/documents/{doc_id}/confirm", response_model=DocumentOut)
def session_confirm_document(
    session_id: int,
    doc_id: int,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> DocumentOut:
    _, citizen = _session(db, user, session_id)
    return confirm_document_for_user(db, citizen, doc_id)


@router.delete("/sessions/{session_id}/documents/{doc_id}", status_code=204)
def session_delete_document(
    session_id: int,
    doc_id: int,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Response:
    _, citizen = _session(db, user, session_id)
    doc = own_document(db, citizen, doc_id)
    delete_document(db, doc)
    db.commit()
    return Response(status_code=204)


@router.get("/sessions/{session_id}/consistency", response_model=ConsistencyReport)
def session_consistency(
    session_id: int,
    as_of: date | None = None,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> ConsistencyReport:
    _, citizen = _session(db, user, session_id)
    return user_report(db, citizen.id, as_of)


@router.get("/sessions/{session_id}/applications", response_model=list[ApplicationSummary])
def session_list_applications(
    session_id: int, user: User = Depends(operator), db: Session = Depends(get_db)
) -> list[ApplicationSummary]:
    _, citizen = _session(db, user, session_id)
    return app_service.list_applications(db, citizen.id)


@router.get("/sessions/{session_id}/applications/{scheme_id}", response_model=Workspace)
def session_application_workspace(
    session_id: int,
    scheme_id: str,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Workspace:
    _, citizen = _session(db, user, session_id)
    try:
        return app_service.workspace(db, citizen.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc


@router.post("/sessions/{session_id}/applications/{scheme_id}", response_model=ActionResult)
def session_application_action(
    session_id: int,
    scheme_id: str,
    body: Action,
    request: Request,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> ActionResult:
    _, citizen = _session(db, user, session_id)
    return perform_application_action(db, user.id, citizen.id, scheme_id, body, request)


@router.get("/sessions/{session_id}/applications/{scheme_id}/sheet.pdf")
def session_application_sheet(
    session_id: int,
    scheme_id: str,
    lang: str = "en",
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Response:
    session, citizen = _session(db, user, session_id)
    try:
        ws = app_service.workspace(db, citizen.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc
    lang = lang if lang in SHEET_LANGS else "en"
    label = f"Walk-in Citizen ({assistance_id(session)})"
    pdf = build_sheet(ws, label, lang, date.today())
    return _download(pdf, "application/pdf", f"application-sheet-{scheme_id}-{lang}.pdf")


@router.get("/sessions/{session_id}/applications/{scheme_id}/pack.zip")
def session_application_pack(
    session_id: int,
    scheme_id: str,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Response:
    session, citizen = _session(db, user, session_id)
    try:
        ws = app_service.workspace(db, citizen.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc
    label = f"Walk-in Citizen ({assistance_id(session)})"
    data = build_application_pack(db, citizen.id, ws, label, date.today())
    return _download(data, "application/zip", f"application-pack-{scheme_id}.zip")


class ExtendRequest(BaseModel):
    citizen_confirmed: bool


@router.post("/sessions/{session_id}/extend", response_model=SessionOut)
def extend_operator_session(
    session_id: int,
    body: ExtendRequest,
    request: Request,
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> SessionOut:
    if not body.citizen_confirmed:
        raise HTTPException(422, {"code": "confirmation_required"})
    session, _ = _session(db, user, session_id)
    if not extend_session(session):
        raise HTTPException(409, {"code": "max_extensions_reached"})
    record(
        db,
        "operator.session_extend",
        actor_user_id=user.id,
        target=f"operator_session:{session_id}",
        request=request,
    )
    db.commit()
    return SessionOut.model_validate(session_summary(db, session))


@router.get("/sessions/{session_id}/results", response_model=StudentResults)
def results(
    session_id: int, user: User = Depends(operator), db: Session = Depends(get_db)
) -> StudentResults:
    _, citizen = _session(db, user, session_id)
    return student_results(db, citizen.id)


@router.get("/sessions/{session_id}/checklist.pdf")
def checklist(
    session_id: int,
    request: Request,
    lang: str = "en",
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Response:
    session, citizen = _session(db, user, session_id)
    aid = assistance_id(session)
    pdf = build_report(
        student_results(db, citizen.id),
        f"Walk-in Citizen ({aid})",
        lang if lang in ("en", "mr", "hi") else "en",
    )
    record(db, "operator.report_downloaded", actor_user_id=user.id,
           target=f"operator_session:{session_id}", request=request)  # fmt: skip
    db.commit()
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="precheck_{aid}.pdf"',
            "Cache-Control": "no-store",
        },
    )


ALLOWED_STEPS = {"consent", "profile", "eligibility", "documents", "report", "cleanup"}


@router.delete("/sessions/{session_id}", status_code=204)
def end(
    session_id: int,
    request: Request,
    steps_done: list[str] = Query(default=[]),
    user: User = Depends(operator),
    db: Session = Depends(get_db),
) -> Response:
    session, _ = _session(db, user, session_id)
    end_session(db, session)
    safe_steps = [s for s in steps_done if s in ALLOWED_STEPS]
    record(
        db,
        "operator.session_end",
        actor_user_id=user.id,
        target=f"operator_session:{session_id}",
        details={"steps_done": safe_steps} if safe_steps else None,
        request=request,
    )
    db.commit()
    return Response(status_code=204)
