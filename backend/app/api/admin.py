"""Super-admin endpoints: create and list users of any role; colleges and their admins."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import CreateUserRequest, UserOut
from app.core import audit
from app.core.db import get_db
from app.core.deps import require_roles
from app.core.security import hash_password
from app.models import Institution, InstitutionMember, Role, User
from app.schemes.audit import AuditReport as SchemeAuditReport
from app.schemes.audit import audit_all
from app.schemes.versioning import published_schemes

router = APIRouter(prefix="/api/admin", tags=["admin"])

super_admin_only = require_roles(Role.SUPER_ADMIN)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: CreateUserRequest,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> User:
    if body.role == Role.OPERATOR:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="role_retired")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email_taken")
    user = User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        preferred_language=body.preferred_language,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        "admin.user_created",
        actor_user_id=admin.id,
        target=f"user:{user.id}",
        details={"role": body.role.value},
        request=request,
    )
    db.commit()
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(
    _admin: User = Depends(super_admin_only), db: Session = Depends(get_db)
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)))


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> None:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user_not_found")
    if target.id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="cannot_delete_self")
    if target.role == Role.SUPER_ADMIN:
        other_admins = db.scalars(
            select(User.id).where(
                User.role == Role.SUPER_ADMIN,
                User.is_active.is_(True),
                User.id != target.id,
            )
        ).all()
        if not other_admins:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="last_super_admin")
    audit.record(
        db,
        "admin.user_deleted",
        actor_user_id=admin.id,
        target=f"user:{target.id}",
        details={"email": target.email, "role": target.role.value},
        request=request,
    )
    db.delete(target)
    db.commit()


# ---------------------------------------------------------------- colleges (institutions)
# A college admin account only sees a college after the super admin links it here
# (InstitutionMember with member_role="admin"). One college per college admin, so the
# institute endpoints always know which college an admin manages.


class InstitutionIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    code: str = Field(pattern=r"^[A-Z0-9_-]{2,40}$")
    district: str | None = Field(default=None, max_length=80)


class LinkAdminIn(BaseModel):
    user_id: int


class CollegeOut(BaseModel):
    id: int
    name: str
    code: str
    district: str | None
    synthetic: bool
    status: str = "approved"
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    registration_number: str | None = None
    review_note: str | None = None
    students: int
    admins: list[UserOut]


class ReviewInstitutionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


def _college_out(db: Session, inst: Institution) -> CollegeOut:
    members = list(
        db.scalars(select(InstitutionMember).where(InstitutionMember.institution_id == inst.id))
    )
    admin_ids = [m.user_id for m in members if m.member_role == "admin"]
    admins = (
        list(db.scalars(select(User).where(User.id.in_(admin_ids)).order_by(User.id)))
        if admin_ids
        else []
    )
    return CollegeOut(
        id=inst.id,
        name=inst.name,
        code=inst.code,
        district=inst.district,
        synthetic=inst.synthetic,
        status=inst.status,
        address=inst.address,
        contact_email=inst.contact_email,
        contact_phone=inst.contact_phone,
        registration_number=inst.registration_number,
        review_note=inst.review_note,
        students=sum(1 for m in members if m.member_role == "student"),
        admins=[UserOut.model_validate(a) for a in admins],
    )


def _get_institution(db: Session, institution_id: int) -> Institution:
    inst = db.get(Institution, institution_id)
    if inst is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="institution_not_found")
    return inst


@router.get("/institutions", response_model=list[CollegeOut])
def list_institutions(
    _admin: User = Depends(super_admin_only), db: Session = Depends(get_db)
) -> list[CollegeOut]:
    return [_college_out(db, i) for i in db.scalars(select(Institution).order_by(Institution.name))]


@router.post("/institutions", response_model=CollegeOut, status_code=status.HTTP_201_CREATED)
def create_institution(
    body: InstitutionIn,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> CollegeOut:
    if db.scalar(select(Institution).where(Institution.code == body.code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="code_taken")
    inst = Institution(
        name=body.name.strip(), code=body.code, district=body.district, synthetic=False
    )
    db.add(inst)
    db.flush()
    audit.record(
        db,
        "admin.institution_created",
        actor_user_id=admin.id,
        target=f"institution:{inst.id}",
        request=request,
    )
    db.commit()
    return _college_out(db, inst)


@router.post("/institutions/{institution_id}/admins", response_model=CollegeOut)
def link_admin(
    institution_id: int,
    body: LinkAdminIn,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> CollegeOut:
    inst = _get_institution(db, institution_id)
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="user_not_found")
    if user.role != Role.INSTITUTE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="not_institute_admin"
        )
    existing = db.scalar(
        select(InstitutionMember).where(
            InstitutionMember.user_id == user.id, InstitutionMember.member_role == "admin"
        )
    )
    if existing is not None and existing.institution_id != inst.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="admin_of_other_institution"
        )
    if existing is None:
        db.add(InstitutionMember(institution_id=inst.id, user_id=user.id, member_role="admin"))
        audit.record(
            db,
            "admin.institution_admin_linked",
            actor_user_id=admin.id,
            target=f"institution:{inst.id}",
            details={"user_id": user.id},
            request=request,
        )
        db.commit()
    return _college_out(db, inst)


@router.delete("/institutions/{institution_id}/admins/{user_id}", response_model=CollegeOut)
def unlink_admin(
    institution_id: int,
    user_id: int,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> CollegeOut:
    inst = _get_institution(db, institution_id)
    member = db.scalar(
        select(InstitutionMember).where(
            InstitutionMember.institution_id == inst.id,
            InstitutionMember.user_id == user_id,
            InstitutionMember.member_role == "admin",
        )
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not_linked")
    db.delete(member)
    audit.record(
        db,
        "admin.institution_admin_unlinked",
        actor_user_id=admin.id,
        target=f"institution:{inst.id}",
        details={"user_id": user_id},
        request=request,
    )
    db.commit()
    return _college_out(db, inst)


@router.post("/institutions/{institution_id}/review", response_model=CollegeOut)
def review_institution(
    institution_id: int,
    body: ReviewInstitutionIn,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> CollegeOut:
    inst = _get_institution(db, institution_id)
    inst.status = body.decision
    inst.review_note = body.note.strip() if body.note else None
    audit.record(
        db,
        f"admin.institution_{body.decision}",
        actor_user_id=admin.id,
        target=f"institution:{inst.id}",
        details={"note": inst.review_note},
        request=request,
    )
    db.commit()
    return _college_out(db, inst)


@router.delete("/institutions/{institution_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_institution(
    institution_id: int,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> None:
    inst = _get_institution(db, institution_id)
    audit.record(
        db,
        "admin.institution_deleted",
        actor_user_id=admin.id,
        target=f"institution:{inst.id}",
        details={"code": inst.code, "name": inst.name},
        request=request,
    )
    db.delete(inst)
    db.commit()


@router.get("/scheme-audit", response_model=SchemeAuditReport)
def scheme_audit(
    _admin: User = Depends(super_admin_only), db: Session = Depends(get_db)
) -> SchemeAuditReport:
    """Automated audit of every published real scheme (journey v2, J1). Read-only.

    The same checks as scripts/audit_schemes.py, over the versions students see now.
    """
    return audit_all(published_schemes(db))
