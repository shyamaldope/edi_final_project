"""Placeholder "home" endpoint for each role area.

Each area will hold that role's real features in later phases (student wizard,
institute dashboard, operator mode, review queue, admin panel). In Phase 0 they
prove that role-based access works end to end.

Access rule: each area allows its own role. The super admin may also open the
institute, operator, reviewer and admin areas, but NOT the student area, because
that will hold a student's personal documents.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.deps import require_roles
from app.models import Role, User

router = APIRouter(prefix="/api", tags=["areas"])


class AreaHome(BaseModel):
    area: str
    role: Role
    full_name: str


def _home(area: str, user: User) -> AreaHome:
    return AreaHome(area=area, role=user.role, full_name=user.full_name)


@router.get("/student/home", response_model=AreaHome)
def student_home(user: User = Depends(require_roles(Role.STUDENT))) -> AreaHome:
    return _home("student", user)


@router.get("/institute/home", response_model=AreaHome)
def institute_home(
    user: User = Depends(require_roles(Role.INSTITUTE_ADMIN, Role.SUPER_ADMIN)),
) -> AreaHome:
    return _home("institute", user)


@router.get("/operator/home", response_model=AreaHome)
def operator_home(
    user: User = Depends(require_roles(Role.OPERATOR, Role.SUPER_ADMIN)),
) -> AreaHome:
    return _home("operator", user)


@router.get("/reviewer/home", response_model=AreaHome)
def reviewer_home(
    user: User = Depends(require_roles(Role.REVIEWER, Role.SUPER_ADMIN)),
) -> AreaHome:
    return _home("reviewer", user)


@router.get("/admin/home", response_model=AreaHome)
def admin_home(user: User = Depends(require_roles(Role.SUPER_ADMIN))) -> AreaHome:
    return _home("admin", user)
