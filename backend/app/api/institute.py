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

import csv
import io
import secrets
import time
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import require_roles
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
from app.institutions.readiness import refresh_snapshot
from app.models import Institution, InstitutionInvite, InstitutionMember, Role, User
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
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        email = (row.get("email") or "").strip().lower()
        if "@" not in email:
            continue
        year = (row.get("course_year") or "").strip()
        invite = InstitutionInvite(
            institution_id=inst.id,
            email=email,
            token=secrets.token_urlsafe(24),
            course_stream=(row.get("course_stream") or "").strip() or None,
            course_year=int(year) if year.isdigit() else None,
            category=(row.get("category") or "").strip().upper() or None,
            district=(row.get("district") or "").strip() or None,
        )
        db.add(invite)
        out.append(
            InviteOut(email=email, link=f"{get_settings().frontend_url}/join/{invite.token}")
        )
    record(db, "institute.invite", actor_user_id=user.id, target=f"institution:{inst.id}",
           details={"count": len(out)}, request=request)  # fmt: skip
    db.commit()
    return out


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


@router.post("/institutions/join", response_model=Membership)
def join(
    body: JoinRequest,
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> Membership:
    invite = db.scalar(select(InstitutionInvite).where(InstitutionInvite.token == body.token))
    if invite is None or invite.used_at is not None:
        raise HTTPException(404, "invite_not_found")
    inst = db.get(Institution, invite.institution_id)
    if inst is None:
        raise HTTPException(404, "institution_not_found")
    exists = db.scalar(
        select(InstitutionMember).where(
            InstitutionMember.institution_id == inst.id, InstitutionMember.user_id == user.id
        )
    )
    if exists is None:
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
    invite.used_at = datetime.now(UTC)
    record(db, "institution.join", actor_user_id=user.id, target=f"institution:{inst.id}",
           request=request)  # fmt: skip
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
