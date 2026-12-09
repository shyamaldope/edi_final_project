"""Student profile form + application preparation and tracking (students only).

See app/applications/service.py for what the app does and, on purpose, does not do
(no portal submission, no portal passwords, no invented reference numbers).
"""

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.applications import service
from app.applications.autofill import FillPlan, fill_plan, issue_code, redeem_code
from app.applications.service import ApplicationSummary, WorkflowError, Workspace
from app.applications.sheet import SHEET_LANGS, build_application_pack, build_sheet
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.core.rate_limit import limiter, login_limit
from app.models import Role, User
from app.profile.onboarding import ProfileForm, profile_form

router = APIRouter(prefix="/api", tags=["applications"])
student = require_roles(Role.STUDENT)


def _fail(exc: WorkflowError) -> HTTPException:
    code = 404 if exc.code == "scheme_not_found" else 409
    if exc.code in (
        "bad_reference",
        "bad_status",
        "bad_draft_field",
        "bad_draft_value",
        "sensitive_value",
    ):
        code = 422
    return HTTPException(code, {"code": exc.code})


@router.get("/profile/form", response_model=ProfileForm)
def get_profile_form(user: User = Depends(student), db: Session = Depends(get_db)) -> ProfileForm:
    """The guided profile: only questions some published scheme needs, in sections."""
    return profile_form(db, user.id)


@router.get("/applications", response_model=list[ApplicationSummary])
def list_applications(
    user: User = Depends(student), db: Session = Depends(get_db)
) -> list[ApplicationSummary]:
    return service.list_applications(db, user.id)


@router.get("/applications/{scheme_id}", response_model=Workspace)
def get_workspace(
    scheme_id: str, user: User = Depends(student), db: Session = Depends(get_db)
) -> Workspace:
    try:
        return service.workspace(db, user.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc


def _download(data: bytes, media_type: str, filename: str) -> Response:
    return Response(
        data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/applications/{scheme_id}/sheet.pdf")
def application_sheet(
    scheme_id: str,
    request: Request,
    lang: str = "en",
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> Response:
    """The application sheet (journey v2 Step 7): every form field with the student's
    confirmed value and where it came from. English or Marathi."""
    try:
        ws = service.workspace(db, user.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc
    lang = lang if lang in SHEET_LANGS else "en"
    pdf = build_sheet(ws, user.full_name, lang, date.today())
    record(db, "application.sheet", actor_user_id=user.id, target=scheme_id, request=request)
    db.commit()
    return _download(pdf, "application/pdf", f"application-sheet-{scheme_id}-{lang}.pdf")


@router.get("/applications/{scheme_id}/pack.zip")
def application_pack(
    scheme_id: str, request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    """Both sheets, the scheme's confirmed documents resized, and a text summary."""
    try:
        ws = service.workspace(db, user.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc
    data = build_application_pack(db, user.id, ws, user.full_name, date.today())
    record(db, "application.pack", actor_user_id=user.id, target=scheme_id, request=request)
    db.commit()
    return _download(data, "application/zip", f"application-pack-{scheme_id}.zip")


class FillCode(BaseModel):
    code: str
    expires_at: str


@router.post("/applications/{scheme_id}/fill-code", response_model=FillCode)
def fill_code(
    scheme_id: str, request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> FillCode:
    """A one-time code (5 minutes) the student types into the autofill extension.
    Only after the review gate: approved, and nothing changed since."""
    try:
        ws = service.workspace(db, user.id, scheme_id)
    except WorkflowError as exc:
        raise _fail(exc) from exc
    if not ws.fill_ready:
        raise HTTPException(409, {"code": "review_needed"})
    code, expires = issue_code(user.id, scheme_id)
    record(db, "application.fill_code", actor_user_id=user.id, target=scheme_id, request=request)
    db.commit()
    return FillCode(code=code, expires_at=expires.isoformat())


class FillRequest(BaseModel):
    code: str = Field(min_length=4, max_length=16)
    url: str = Field(max_length=500)  # the page the extension is on


@router.post("/fill", response_model=FillPlan)
@limiter.limit(login_limit)
def fill(request: Request, body: FillRequest, db: Session = Depends(get_db)) -> FillPlan:
    """Called by the extension (no login: the one-time code is the permission).
    Returns what may be filled on that page; the code is used up."""
    owner = redeem_code(body.code)
    if owner is None:
        raise HTTPException(404, {"code": "bad_code"})
    user_id, scheme_id = owner
    plan = fill_plan(service.workspace(db, user_id, scheme_id), body.url)
    record(
        db,
        "application.fill_plan",
        actor_user_id=user_id,
        target=scheme_id,
        details={"page": plan.page_id, "fields": len(plan.fill), "reason": plan.reason},
        request=request,
    )
    db.commit()
    return plan


class Action(BaseModel):
    action: Literal["start", "save_draft", "approve", "hand_off", "reference", "government_status"]
    # The student must tick "I checked these details" before approving.
    confirm: bool = False
    draft: dict[str, Any] | None = None
    reference: str | None = Field(default=None, max_length=60)
    status: str | None = None
    note: str | None = Field(default=None, max_length=500)


class ActionResult(BaseModel):
    workspace: Workspace
    official_link: str | None = None  # only for hand_off


def perform_application_action(
    db: Session,
    actor_user_id: int,
    target_user_id: int,
    scheme_id: str,
    body: Action,
    request: Request,
) -> ActionResult:
    """Shared application action handler for both Student and CSC Operator sessions."""
    link = None
    try:
        if body.action == "start":
            service.start(db, target_user_id, scheme_id)
        elif body.action == "save_draft":
            service.save_draft(db, target_user_id, scheme_id, body.draft or {})
        elif body.action == "approve":
            if not body.confirm:
                raise HTTPException(422, {"code": "confirmation_required"})
            service.approve(db, target_user_id, scheme_id)
        elif body.action == "hand_off":
            link = service.hand_off(db, target_user_id, scheme_id)
        elif body.action == "reference":
            service.set_reference(db, target_user_id, scheme_id, body.reference or "")
        else:
            service.set_government_status(
                db, target_user_id, scheme_id, body.status or "", body.note
            )
    except WorkflowError as exc:
        db.rollback()
        raise _fail(exc) from exc
    record(
        db,
        f"application.{body.action}",
        actor_user_id=actor_user_id,
        target=scheme_id,
        details={"status": body.status} if body.status else None,
        request=request,
    )
    db.commit()
    return ActionResult(
        workspace=service.workspace(db, target_user_id, scheme_id), official_link=link
    )


@router.post("/applications/{scheme_id}", response_model=ActionResult)
def act(
    scheme_id: str,
    body: Action,
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> ActionResult:
    return perform_application_action(db, user.id, user.id, scheme_id, body, request)
