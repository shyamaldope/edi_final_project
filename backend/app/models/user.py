"""Users, roles and refresh tokens (SPEC §1, §9)."""

import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Role(enum.StrEnum):
    """The five roles from SPEC §9. A user has exactly one role."""

    STUDENT = "student"
    INSTITUTE_ADMIN = "institute_admin"
    OPERATOR = "operator"  # CSC / Aaple Sarkar Seva Kendra operator
    # RETIRED: scheme review now happens in the Admin workspace. The value stays only so
    # old database rows still load; no endpoint accepts it and login is refused.
    REVIEWER = "reviewer"
    SUPER_ADMIN = "super_admin"


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Stored as plain text (native_enum=False) so adding a role later is a simple change.
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=32, values_callable=lambda e: [r.value for r in e])
    )
    preferred_language: Mapped[str] = mapped_column(String(5), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RefreshToken(TimestampMixin, Base):
    """One row per issued refresh token, so we can revoke it (logout, rotation)."""

    __tablename__ = "refresh_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
