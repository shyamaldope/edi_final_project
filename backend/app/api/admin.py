"""Super-admin endpoints: create and list users of any role."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import CreateUserRequest, UserOut
from app.core import audit
from app.core.db import get_db
from app.core.deps import require_roles
from app.core.security import hash_password
from app.models import Role, User

router = APIRouter(prefix="/api/admin", tags=["admin"])

super_admin_only = require_roles(Role.SUPER_ADMIN)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: CreateUserRequest,
    request: Request,
    admin: User = Depends(super_admin_only),
    db: Session = Depends(get_db),
) -> User:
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
