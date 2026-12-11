"""FastAPI dependencies for authentication and role checks.

Usage in an endpoint:

    @router.get("/x")
    def x(user: User = Depends(require_roles(Role.SUPER_ADMIN))): ...
"""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import TokenError, decode_token
from app.models import Role, User

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Read the access token from `Authorization: Bearer ...` and load the user."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not_authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenError:
        raise unauthorized from None
    user = db.get(User, payload.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    if user.role in (Role.REVIEWER, Role.OPERATOR):
        # Reviewer and CSC operator logins are retired; old tokens stop working too.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="role_retired")
    return user


def require_roles(*allowed: Role) -> Callable[..., User]:
    """Dependency factory: allow only users whose role is in `allowed`.

    Returns 403 (not 401) when the user is logged in but has the wrong role.
    """

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden_role")
        return user

    return checker
