"""College batch dashboard API (SPEC F14, F17) and the student side of joining.

Institute admin (or super admin, with ?institution_id=):
  GET  /api/institute/dashboard       readiness table + counts + common issues
  GET  /api/institute/export.csv      the same rows as CSV for the scholarship cell
  GET  /api/institute/analytics       grouped issues (groups < 10 hidden)
  POST /api/institute/invites         CSV of students -> invite links
  POST /api/institute/reminders       email students with issues (who opted in)
  POST /api/institute/refresh         recompute snapshots of consenting students
Student:
  POST /api/institutions/join         use an invite link
  GET  /api/institutions/mine         which institutes I belong to
"""

import secrets
import threading
import time
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import _issue_tokens
from app.api.schemas import Language, NameStr, TokenResponse
from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db, get_sessionmaker
from app.core.deps import require_roles
from app.core.security import hash_password, verify_password
from app.institutions.dashboard import (
    Analytics,
    Dashboard,
    Filters,
    analytics,
    build_dashboard,
    export_csv,
    shared_user_ids,
    student_rows,
)
from app.institutions.invites import (
    CSVValidationError,
    InviteBatchOut,
    InviteListOut,
    InvitePreviewOut,
    InviteRowInput,
    _aware,
    batch_to_out,
    create_and_send_invites,
    create_invite_batch,
    invite_state,
    list_invites,
    preview_invite_csv,
    process_invite_batch,
    queue_retry_failed_invites,
    resend_invite,
    send_verification_code,
)
from app.institutions.readiness import refresh_snapshot
from app.jobs.tasks import send_invite_batch_task
from app.models import (
    Institution,
    InstitutionInvite,
    InstitutionMember,
    InviteBatch,
    Role,
    User,
)
from app.notifications.notifier import SmtpConfigError, get_notifier
from app.notifications.service import notify

router = APIRouter(prefix="/api", tags=["institute"])
admins = require_roles(Role.INSTITUTE_ADMIN, Role.SUPER_ADMIN)
student = require_roles(Role.STUDENT)


def my_institution(db: Session, user: User, institution_id: int | None = None) -> Institution:
    """The institute an admin manages. A super admin must name one."""
    if user.role == Role.SUPER_ADMIN:
        inst = db.get(Institution, institution_id) if institution_id else None
    else:
        member = db.scalar(
            select(InstitutionMember).where(
                InstitutionMember.user_id == user.id, InstitutionMember.member_role == "admin"
            )
        )
        inst = db.get(Institution, member.institution_id) if member else None
    if inst is None:
        raise HTTPException(404, "institution_not_found")
    if user.role != Role.SUPER_ADMIN and inst.status != "approved":
        raise HTTPException(403, {"code": f"institution_{inst.status}"})
    return inst


class InstituteStatusOut(BaseModel):
    status: str  # pending | approved | rejected | unlinked
    institution_name: str | None = None
    review_note: str | None = None
    registration_number: str | None = None


@router.get("/institute/status", response_model=InstituteStatusOut)
def institute_status(
    user: User = Depends(admins), db: Session = Depends(get_db)
) -> InstituteStatusOut:
    if user.role == Role.SUPER_ADMIN:
        return InstituteStatusOut(status="approved")
    member = db.scalar(
        select(InstitutionMember).where(
            InstitutionMember.user_id == user.id, InstitutionMember.member_role == "admin"
        )
    )
    inst = db.get(Institution, member.institution_id) if member else None
    if inst is None:
        return InstituteStatusOut(status="unlinked")
    return InstituteStatusOut(
        status=inst.status,
        institution_name=inst.name,
        review_note=inst.review_note,
        registration_number=inst.registration_number,
    )


class InstitutionOut(BaseModel):
    id: int
    name: str
    code: str
    district: str | None
    synthetic: bool


@router.get("/institute/institutions", response_model=list[InstitutionOut])
def institutions(user: User = Depends(admins), db: Session = Depends(get_db)) -> list[Institution]:
    """Institutions this user may open: all of them for a super admin (who must pick
    one), only the ones they administer for an institute admin."""
    query = select(Institution).order_by(Institution.name)
    if user.role != Role.SUPER_ADMIN:
        query = query.join(
            InstitutionMember, InstitutionMember.institution_id == Institution.id
        ).where(
            InstitutionMember.user_id == user.id,
            InstitutionMember.member_role == "admin",
            Institution.status == "approved",
        )
    return list(db.scalars(query))


class InstituteDashboard(Dashboard):
    institution: str
    elapsed_ms: float


@router.get("/institute/dashboard", response_model=InstituteDashboard)
def get_dashboard(
    filters: Filters = Depends(),
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> InstituteDashboard:
    started = time.perf_counter()
    inst = my_institution(db, user, institution_id)
    board = build_dashboard(db, inst.id, filters)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    return InstituteDashboard(**board.model_dump(), institution=inst.name, elapsed_ms=elapsed)


@router.get("/institute/export.csv")
def export(
    request: Request,
    filters: Filters = Depends(),
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> Response:
    inst = my_institution(db, user, institution_id)
    board = build_dashboard(db, inst.id, filters)
    record(db, "institute.export", actor_user_id=user.id, target=f"institution:{inst.id}",
           details={"rows": len(board.rows)}, request=request)  # fmt: skip
    db.commit()
    return Response(
        export_csv(board.rows),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="readiness_{inst.code}.csv"'},
    )


@router.get("/institute/analytics", response_model=Analytics)
def institute_analytics(
    institution_id: int | None = None, user: User = Depends(admins), db: Session = Depends(get_db)
) -> Analytics:
    inst = my_institution(db, user, institution_id)
    return analytics(student_rows(db, inst.id))


class InviteOut(BaseModel):
    email: str
    link: str
    delivery_status: str = "sent"
    delivery_error: str | None = None


class SendInvitesRequest(BaseModel):
    rows: list[InviteRowInput]


class SendInvitesResult(BaseModel):
    batch_id: int | None = None
    batch_status: str = "completed"
    delivery_mode: str
    queued: int = 0
    sent: int
    failed: int
    skipped: int
    invitations: list[InviteOut]


class BulkResendResult(BaseModel):
    delivery_mode: str
    sent: int
    failed: int


def _dispatch_batch(db: Session, batch_id: int) -> None:
    """Run batch via Celery when Redis is configured, in-process in tests, or background thread."""
    settings = get_settings()
    if settings.redis_url:
        send_invite_batch_task.delay(batch_id)
        return
    if settings.app_env == "test":
        process_invite_batch(db, batch_id, throttle_s=0.0)
        return

    def _runner() -> None:
        with get_sessionmaker()() as worker_db:
            process_invite_batch(worker_db, batch_id)

    threading.Thread(target=_runner, daemon=True).start()


@router.post("/institute/invites/preview", response_model=InvitePreviewOut)
async def preview_invites(
    file: UploadFile = File(...),
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> InvitePreviewOut:
    """Validate a CSV of students without creating or sending invitations."""
    inst = my_institution(db, user, institution_id)
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        return preview_invite_csv(db, inst.id, text)
    except CSVValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc


@router.post("/institute/invites/send", response_model=SendInvitesResult)
def send_invites_endpoint(
    body: SendInvitesRequest,
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> SendInvitesResult:
    """Validate SMTP, queue invitations from validated rows, and dispatch background delivery."""
    inst = my_institution(db, user, institution_id)
    settings = get_settings()
    try:
        batch, created, skipped = create_invite_batch(
            db,
            inst,
            body.rows,
            created_by_user_id=user.id,
            require_smtp=settings.app_env != "test",
        )
    except SmtpConfigError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc

    frontend_url = settings.frontend_url
    record(
        db,
        "institute.invite",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        details={"batch_id": batch.id, "queued": len(created), "skipped": skipped},
        request=request,
    )
    db.commit()
    if created:
        _dispatch_batch(db, batch.id)
        db.refresh(batch)

    out = [
        InviteOut(
            email=inv.email,
            link=f"{frontend_url}/join/{inv.token}",
            delivery_status=inv.delivery_status,
            delivery_error=inv.delivery_error,
        )
        for inv in created
    ]
    return SendInvitesResult(
        batch_id=batch.id,
        batch_status=batch.status,
        delivery_mode=batch.delivery_mode,
        queued=batch.queued,
        sent=batch.smtp_accepted,
        failed=batch.failed,
        skipped=skipped,
        invitations=out,
    )


@router.get("/institute/invites/batches/{batch_id}", response_model=InviteBatchOut)
def get_invite_batch(
    batch_id: int,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> InviteBatchOut:
    """Live progress of an invitation batch, scoped to the admin's institution."""
    inst = my_institution(db, user, institution_id)
    batch = db.get(InviteBatch, batch_id)
    if batch is None or batch.institution_id != inst.id:
        raise HTTPException(404, "batch_not_found")
    return batch_to_out(batch)


@router.post("/institute/invites/retry-failed", response_model=InviteBatchOut)
def retry_failed_invites_endpoint(
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> InviteBatchOut:
    """Re-queue all failed invitations for this institution without creating duplicate rows."""
    inst = my_institution(db, user, institution_id)
    settings = get_settings()
    try:
        batch = queue_retry_failed_invites(
            db, inst, created_by_user_id=user.id, require_smtp=settings.app_env != "test"
        )
    except SmtpConfigError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    record(
        db,
        "institute.invite_retry_failed",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        details={"batch_id": batch.id, "queued": batch.total},
        request=request,
    )
    db.commit()
    if batch.total > 0:
        _dispatch_batch(db, batch.id)
        db.refresh(batch)
    return batch_to_out(batch)


@router.post("/institute/invites", response_model=list[InviteOut])
async def create_invites(
    request: Request,
    file: UploadFile = File(...),
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> list[InviteOut]:
    """CSV columns: email, course_stream, course_year, category, district."""
    inst = my_institution(db, user, institution_id)
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        preview = preview_invite_csv(db, inst.id, text)
    except CSVValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    ready_rows = [
        InviteRowInput(
            email=r.email,
            course_stream=r.course_stream,
            course_year=r.course_year,
            category=r.category,
            district=r.district,
        )
        for r in preview.rows
        if r.status == "ready"
    ]
    try:
        result = create_and_send_invites(db, inst, ready_rows, created_by_user_id=user.id)
    except SmtpConfigError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    frontend_url = get_settings().frontend_url
    created: list[InstitutionInvite] = result["created"]  # type: ignore[assignment]
    out = [
        InviteOut(
            email=inv.email,
            link=f"{frontend_url}/join/{inv.token}",
            delivery_status=inv.delivery_status,
            delivery_error=inv.delivery_error,
        )
        for inv in created
    ]
    record(
        db,
        "institute.invite",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        details={"sent": result["sent"], "failed": result["failed"]},
        request=request,
    )
    db.commit()
    return out


@router.get("/institute/invites", response_model=InviteListOut)
def get_invites(
    institution_id: int | None = None, user: User = Depends(admins), db: Session = Depends(get_db)
) -> InviteListOut:
    inst = my_institution(db, user, institution_id)
    return list_invites(db, inst)


@router.post("/institute/invites/{invite_id}/resend", response_model=BulkResendResult)
def resend_one_invite(
    invite_id: int,
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> BulkResendResult:
    inst = my_institution(db, user, institution_id)
    invite = db.get(InstitutionInvite, invite_id)
    if invite is None or invite.institution_id != inst.id:
        raise HTTPException(404, "invite_not_found")
    if invite.used_at is not None:
        raise HTTPException(409, "invite_already_used")
    if invite.revoked_at is not None:
        raise HTTPException(409, "invite_revoked")
    try:
        ok = resend_invite(inst, invite)
    except SmtpConfigError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    record(
        db,
        "institute.invite_resend",
        actor_user_id=user.id,
        target=f"invite:{invite.id}",
        details={"sent": ok},
        request=request,
    )
    db.commit()
    return BulkResendResult(
        delivery_mode=get_notifier().name, sent=1 if ok else 0, failed=0 if ok else 1
    )


@router.post("/institute/invites/resend-pending", response_model=BulkResendResult)
def resend_pending_invites(
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> BulkResendResult:
    inst = my_institution(db, user, institution_id)
    settings = get_settings()
    now = datetime.now(UTC)
    rows = list(
        db.scalars(
            select(InstitutionInvite).where(
                InstitutionInvite.institution_id == inst.id,
                InstitutionInvite.used_at.is_(None),
                InstitutionInvite.revoked_at.is_(None),
            )
        )
    )
    if not rows:
        return BulkResendResult(delivery_mode=get_notifier().name, sent=0, failed=0)
    try:
        batch = InviteBatch(
            institution_id=inst.id,
            created_by_user_id=user.id,
            status="queued",
            delivery_mode=get_notifier().name,
            total=len(rows),
            queued=len(rows),
        )
        db.add(batch)
        db.flush()
        if settings.app_env != "test":
            from app.notifications.notifier import validate_smtp_config  # noqa: PLC0415

            validate_smtp_config(require_smtp=True)
        for inv in rows:
            inv.batch_id = batch.id
            inv.token = secrets.token_urlsafe(32)
            inv.expires_at = now + timedelta(days=7)
            inv.delivery_status = "queued"
            inv.delivery_error = None
    except SmtpConfigError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc

    record(
        db,
        "institute.invite_resend_bulk",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        details={"batch_id": batch.id, "queued": len(rows)},
        request=request,
    )
    db.commit()
    _dispatch_batch(db, batch.id)
    db.refresh(batch)
    return BulkResendResult(
        delivery_mode=batch.delivery_mode,
        sent=batch.smtp_accepted,
        failed=batch.failed,
    )


@router.post("/institute/invites/{invite_id}/revoke", status_code=204)
def revoke_one_invite(
    invite_id: int,
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> Response:
    inst = my_institution(db, user, institution_id)
    invite = db.get(InstitutionInvite, invite_id)
    if invite is None or invite.institution_id != inst.id:
        raise HTTPException(404, "invite_not_found")
    if invite.used_at is not None:
        raise HTTPException(409, "invite_already_used")
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(UTC)
        record(
            db,
            "institute.invite_revoke",
            actor_user_id=user.id,
            target=f"invite:{invite.id}",
            request=request,
        )
        db.commit()
    return Response(status_code=204)


class ReminderRequest(BaseModel):
    status: str = "issues"


class ReminderResult(BaseModel):
    sent: int
    skipped: int


@router.post("/institute/reminders", response_model=ReminderResult)
def send_reminders(
    body: ReminderRequest,
    request: Request,
    institution_id: int | None = None,
    user: User = Depends(admins),
    db: Session = Depends(get_db),
) -> ReminderResult:
    """Bulk reminder: only students who share their readiness, have the chosen status,
    gave the notifications consent and opted into institute emails. Once a day."""
    inst = my_institution(db, user, institution_id)
    sent = skipped = 0
    today = date.today().isoformat()
    for row in student_rows(db, inst.id):
        if row.status != body.status:
            continue
        target = db.get(User, row.user_id)
        problems = ", ".join(i.replace("_", " ").replace(":", " - ") for i in row.issues[:3])
        values: dict[str, object] = {
            "institution": inst.name,
            "problems": problems or "your documents",
        }
        key = f"institute:{inst.id}:{row.user_id}:{today}"
        if target and notify(db, target, "institute", values, key) in ("sent", "console_only"):
            sent += 1
        else:
            skipped += 1
    record(db, "institute.reminders", actor_user_id=user.id, target=f"institution:{inst.id}",
           details={"sent": sent, "skipped": skipped}, request=request)  # fmt: skip
    db.commit()
    return ReminderResult(sent=sent, skipped=skipped)


class RefreshResult(BaseModel):
    refreshed: int
    elapsed_ms: float


@router.post("/institute/refresh", response_model=RefreshResult)
def refresh(
    institution_id: int | None = None, user: User = Depends(admins), db: Session = Depends(get_db)
) -> RefreshResult:
    """Re-run the rule engine for consenting students (e.g. after a scheme update)."""
    started = time.perf_counter()
    inst = my_institution(db, user, institution_id)
    member_ids = list(
        db.scalars(
            select(InstitutionMember.user_id).where(
                InstitutionMember.institution_id == inst.id,
                InstitutionMember.member_role == "student",
            )
        )
    )
    shared = shared_user_ids(db, member_ids)
    for user_id in shared:
        refresh_snapshot(db, user_id)
    db.commit()
    return RefreshResult(
        refreshed=len(shared), elapsed_ms=round((time.perf_counter() - started) * 1000, 1)
    )


# ------------------------------------------------------------------ student side


class JoinRequest(BaseModel):
    token: str


class Membership(BaseModel):
    institution_id: int
    name: str
    sharing: bool  # the student's share_institute consent


class InviteInfoOut(BaseModel):
    status: str  # valid | used | expired | revoked
    institution_name: str
    email: str
    course_stream: str | None
    course_year: int | None
    category: str | None
    district: str | None
    expires_at: datetime | None
    account_exists: bool
    delivery_mode: str


class SendCodeOut(BaseModel):
    delivery_mode: str
    sent_to: str


class InviteRegisterRequest(BaseModel):
    full_name: NameStr
    password: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=4, max_length=12)
    preferred_language: Language = "en"


class InviteRegisterOut(BaseModel):
    token: TokenResponse
    membership: Membership


def _active_invite_or_error(db: Session, token: str) -> tuple[InstitutionInvite, Institution]:
    invite = db.scalar(select(InstitutionInvite).where(InstitutionInvite.token == token))
    if invite is None:
        raise HTTPException(404, "invite_not_found")
    if invite.used_at is not None:
        raise HTTPException(409, "invite_already_used")
    if invite.revoked_at is not None:
        raise HTTPException(410, "invite_revoked")
    exp = _aware(invite.expires_at)
    if exp is not None and exp <= datetime.now(UTC):
        raise HTTPException(410, "invite_expired")
    inst = db.get(Institution, invite.institution_id)
    if inst is None:
        raise HTTPException(404, "institution_not_found")
    return invite, inst


def _link_member(db: Session, inst: Institution, user: User, invite: InstitutionInvite) -> None:
    exists = db.scalar(
        select(InstitutionMember).where(
            InstitutionMember.institution_id == inst.id, InstitutionMember.user_id == user.id
        )
    )
    if exists is not None:
        return
    try:
        with db.begin_nested():
            db.add(
                InstitutionMember(
                    institution_id=inst.id,
                    user_id=user.id,
                    member_role="student",
                    course_stream=invite.course_stream,
                    course_year=invite.course_year,
                    category=invite.category,
                    district=invite.district,
                )
            )
            db.flush()
    except IntegrityError:
        # Concurrent request already inserted the membership row (uq_member).
        pass


@router.get("/institutions/invite/{token}", response_model=InviteInfoOut)
def get_invite_info(token: str, db: Session = Depends(get_db)) -> InviteInfoOut:
    """Public inspection of an invitation token before login or registration."""
    invite = db.scalar(select(InstitutionInvite).where(InstitutionInvite.token == token))
    if invite is None:
        raise HTTPException(404, "invite_not_found")
    inst = db.get(Institution, invite.institution_id)
    if inst is None:
        raise HTTPException(404, "institution_not_found")
    st = invite_state(invite)
    mapped_status = (
        "used"
        if st == "accepted"
        else st
        if st in ("revoked", "expired")
        else "valid"
    )
    existing_user = db.scalar(select(User.id).where(User.email == invite.email.lower()))
    return InviteInfoOut(
        status=mapped_status,
        institution_name=inst.name,
        email=invite.email,
        course_stream=invite.course_stream,
        course_year=invite.course_year,
        category=invite.category,
        district=invite.district,
        expires_at=invite.expires_at,
        account_exists=existing_user is not None,
        delivery_mode=get_notifier().name,
    )


@router.post("/institutions/invite/{token}/send-code", response_model=SendCodeOut)
def send_invite_verification_code(token: str, db: Session = Depends(get_db)) -> SendCodeOut:
    """Send a 6-digit email ownership verification code for a new student registering."""
    invite, inst = _active_invite_or_error(db, token)
    if db.scalar(select(User.id).where(User.email == invite.email.lower())) is not None:
        raise HTTPException(409, "account_exists")
    try:
        send_verification_code(invite, inst.name)
    except Exception as exc:
        raise HTTPException(502, "email_delivery_failed") from exc
    db.commit()
    return SendCodeOut(delivery_mode=get_notifier().name, sent_to=invite.email)


@router.post("/institutions/invite/{token}/register", response_model=InviteRegisterOut)
def register_and_accept_invite(
    token: str,
    body: InviteRegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> InviteRegisterOut:
    """Verify email ownership via code, create student account, log in, and accept invite."""
    invite, inst = _active_invite_or_error(db, token)
    email = invite.email.lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(409, "account_exists")
    exp = _aware(invite.verification_expires_at)
    if (
        not invite.verification_code_hash
        or exp is None
        or exp <= datetime.now(UTC)
        or not verify_password(body.code.strip(), invite.verification_code_hash)
    ):
        raise HTTPException(422, "invalid_verification_code")

    user = User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=Role.STUDENT,
        preferred_language=body.preferred_language,
    )
    db.add(user)
    db.flush()
    _link_member(db, inst, user, invite)
    invite.used_at = datetime.now(UTC)
    invite.accepted_by_user_id = user.id
    invite.verification_code_hash = None
    invite.verification_expires_at = None
    record(db, "auth.register", actor_user_id=user.id, details={"via": "invite"}, request=request)
    record(
        db,
        "institution.join",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        request=request,
    )
    tokens = _issue_tokens(db, user, response)
    db.commit()
    return InviteRegisterOut(
        token=tokens,
        membership=Membership(institution_id=inst.id, name=inst.name, sharing=False),
    )


@router.post("/institutions/join", response_model=Membership)
def join(
    body: JoinRequest,
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> Membership:
    invite, inst = _active_invite_or_error(db, body.token)
    if user.email.lower() != invite.email.lower():
        raise HTTPException(403, "email_mismatch")
    _link_member(db, inst, user, invite)
    invite.used_at = datetime.now(UTC)
    invite.accepted_by_user_id = user.id
    record(
        db,
        "institution.join",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        request=request,
    )
    db.commit()
    return Membership(
        institution_id=inst.id, name=inst.name, sharing=bool(shared_user_ids(db, [user.id]))
    )


@router.get("/institutions/mine", response_model=list[Membership])
def mine(user: User = Depends(student), db: Session = Depends(get_db)) -> list[Membership]:
    sharing = bool(shared_user_ids(db, [user.id]))
    rows = db.execute(
        select(Institution)
        .join(InstitutionMember, InstitutionMember.institution_id == Institution.id)
        .where(InstitutionMember.user_id == user.id)
    ).scalars()
    return [Membership(institution_id=i.id, name=i.name, sharing=sharing) for i in rows]
