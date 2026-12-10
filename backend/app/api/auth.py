"""Authentication endpoints: register, login, refresh, logout, me.

Flow:
  1. POST /login checks the password, returns a short access token in the body and
     sets a refresh token in an httpOnly cookie (scoped to /api/auth).
  2. The frontend keeps the access token in memory only.
  3. When it expires (or the page reloads), POST /refresh swaps the refresh cookie
     for a new access token. The old refresh token is revoked (rotation).
  4. POST /logout revokes the refresh token and clears the cookie.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import (
    LoginRequest,
    RegisterInstituteRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.core import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import limiter, login_limit
from app.core.security import (
    TokenError,
    create_token,
    decode_token,
    encode_token,
    hash_password,
    verify_password,
)
from app.models import Institution, InstitutionMember, RefreshToken, Role, User

router = APIRouter(prefix="/api/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
COOKIE_PATH = "/api/auth"


def _issue_tokens(db: Session, user: User, response: Response) -> TokenResponse:
    """Create an access + refresh token pair, store the refresh id, set the cookie."""
    settings = get_settings()
    access = create_token(user.id, user.role.value, "access")
    refresh = create_token(user.id, user.role.value, "refresh")
    db.add(RefreshToken(jti=refresh.jti, user_id=user.id, expires_at=refresh.expires_at))
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=encode_token(refresh),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        max_age=settings.refresh_token_days * 24 * 3600,
        path=COOKIE_PATH,
    )
    return TokenResponse(
        access_token=encode_token(access),
        expires_in=settings.access_token_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> User:
    """Self-registration is for students only. Other roles are created by a super admin."""
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email_taken")
    user = User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=Role.STUDENT,
        preferred_language=body.preferred_language,
    )
    db.add(user)
    db.flush()  # assigns user.id
    audit.record(
        db,
        "auth.register",
        actor_user_id=user.id,
        details={"account_type": body.account_type},
        request=request,
    )
    db.commit()
    return user


@router.post("/register-institute", status_code=status.HTTP_201_CREATED)
def register_institute(
    body: RegisterInstituteRequest, request: Request, db: Session = Depends(get_db)
) -> dict[str, object]:
    """Public institute registration: always creates a PENDING institution for Admin review."""
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email_taken")
    if db.scalar(select(Institution).where(Institution.code == body.institute_code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="code_taken")

    user = User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=Role.INSTITUTE_ADMIN,
        preferred_language=body.preferred_language,
    )
    db.add(user)
    db.flush()

    inst = Institution(
        name=body.institute_name,
        code=body.institute_code,
        district=body.district.strip(),
        synthetic=False,
        status="pending",
        address=body.address,
        contact_email=email,
        contact_phone=body.contact_phone,
        registration_number=body.registration_number.strip() if body.registration_number else None,
    )
    db.add(inst)
    db.flush()

    db.add(InstitutionMember(institution_id=inst.id, user_id=user.id, member_role="admin"))
    audit.record(
        db,
        "auth.register_institute",
        actor_user_id=user.id,
        target=f"institution:{inst.id}",
        details={"status": "pending", "code": inst.code},
        request=request,
    )
    db.commit()
    return {
        "user": UserOut.model_validate(user).model_dump(),
        "institution_id": inst.id,
        "institution_status": inst.status,
    }


@router.post("/login", response_model=TokenResponse)
@limiter.limit(login_limit)
def login(
    request: Request, response: Response, body: LoginRequest, db: Session = Depends(get_db)
) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        # Same message for "no such user" and "wrong password", so emails can't be probed.
        audit.record(
            db,
            "auth.login_failed",
            actor_user_id=user.id if user else None,
            request=request,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials")
    if user.role == Role.REVIEWER:
        # Scheme review moved into the Admin workspace; old reviewer accounts cannot sign in.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="role_retired")
    tokens = _issue_tokens(db, user, response)
    audit.record(db, "auth.login", actor_user_id=user.id, request=request)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> TokenResponse:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_refresh")
    if refresh_token is None:
        raise unauthorized
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except TokenError:
        raise unauthorized from None
    stored = db.get(RefreshToken, payload.jti)
    if stored is None or stored.revoked_at is not None:
        raise unauthorized
    user = db.get(User, payload.user_id)
    if user is None or not user.is_active or user.role == Role.REVIEWER:
        raise unauthorized
    stored.revoked_at = datetime.now(UTC)  # rotation: each refresh token works once
    tokens = _issue_tokens(db, user, response)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> None:
    """Revoke the refresh token (if valid) and clear the cookie. Always succeeds."""
    if refresh_token:
        try:
            payload = decode_token(refresh_token, expected_type="refresh")
            stored = db.get(RefreshToken, payload.jti)
            if stored is not None and stored.revoked_at is None:
                stored.revoked_at = datetime.now(UTC)
                audit.record(db, "auth.logout", actor_user_id=payload.user_id, request=request)
                db.commit()
        except TokenError:
            pass
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
