"""Password hashing and JWT tokens (SPEC §9).

* Passwords: argon2 (the current recommendation for password hashing).
* Access token: short-lived JWT (default 15 min), sent in the Authorization header.
* Refresh token: longer-lived JWT (default 7 days), kept in an httpOnly cookie so
  JavaScript cannot read it. Each refresh token has an id (`jti`) stored in the
  database, so logout and rotation can revoke it.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()

TokenType = Literal["access", "refresh"]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


@dataclass(frozen=True)
class TokenPayload:
    user_id: int
    role: str
    token_type: TokenType
    jti: str
    expires_at: datetime


class TokenError(Exception):
    """Raised for any invalid, expired or wrong-type token."""


def create_token(user_id: int, role: str, token_type: TokenType) -> TokenPayload:
    """Build the payload for a new token (call `encode_token` to get the string)."""
    settings = get_settings()
    lifetime = (
        timedelta(minutes=settings.access_token_minutes)
        if token_type == "access"  # noqa: S105 (a token kind, not a password)
        else timedelta(days=settings.refresh_token_days)
    )
    return TokenPayload(
        user_id=user_id,
        role=role,
        token_type=token_type,
        jti=uuid.uuid4().hex,
        expires_at=datetime.now(UTC) + lifetime,
    )


def encode_token(payload: TokenPayload) -> str:
    settings = get_settings()
    claims: dict[str, Any] = {
        "sub": str(payload.user_id),
        "role": payload.role,
        "type": payload.token_type,
        "jti": payload.jti,
        "exp": payload.expires_at,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: TokenType) -> TokenPayload:
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:  # expired, bad signature, malformed...
        raise TokenError(str(exc)) from exc
    if claims.get("type") != expected_type:
        raise TokenError("wrong token type")
    return TokenPayload(
        user_id=int(claims["sub"]),
        role=str(claims["role"]),
        token_type=expected_type,
        jti=str(claims["jti"]),
        expires_at=datetime.fromtimestamp(claims["exp"], tz=UTC),
    )
