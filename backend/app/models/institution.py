"""Institutions, readiness snapshots, notifications, operator sessions (SPEC F14, F16).

* `Institution` + `InstitutionMember`: a college (or CSC centre) and its admins /
  students. Student rows carry course, year, category and district from the
  invite CSV, for the dashboard filters and grouped analytics.
* `InstitutionInvite`: one invite link per student email (CSV upload).
* `ReadinessSnapshot`: the last result summary of a student (status + issue codes),
  updated whenever their results are computed. The dashboard reads only this table,
  so it is fast and NEVER sees documents or values (SPEC §9: readiness only).
* `Notification` / `NotificationPref`: emails sent (subject only, no body) and the
  types a user opted into (SPEC F16).
* `OperatorSession`: a CSC walk-in citizen's temporary account, deleted at the end.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

NOTIFICATION_KINDS = ("report", "reminders", "deadlines", "scheme_updates", "institute")


class Institution(TimestampMixin, Base):
    __tablename__ = "institutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(40), unique=True)
    district: Mapped[str | None] = mapped_column(String(80), nullable=True)
    synthetic: Mapped[bool] = mapped_column(default=False)
    # pending | approved | rejected
    status: Mapped[str] = mapped_column(String(20), default="approved")
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    registration_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class InstitutionMember(TimestampMixin, Base):
    __tablename__ = "institution_members"
    __table_args__ = (UniqueConstraint("institution_id", "user_id", name="uq_member"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    member_role: Mapped[str] = mapped_column(String(20))  # admin | student
    course_stream: Mapped[str | None] = mapped_column(String(40), nullable=True)
    course_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    district: Mapped[str | None] = mapped_column(String(80), nullable=True)


class InstitutionInvite(TimestampMixin, Base):
    __tablename__ = "institution_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(255))
    token: Mapped[str] = mapped_column(String(64), unique=True)
    course_stream: Mapped[str | None] = mapped_column(String(40), nullable=True)
    course_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    district: Mapped[str | None] = mapped_column(String(80), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReadinessSnapshot(Base):
    __tablename__ = "readiness_snapshots"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(20))  # ready | issues | not_started
    eligible: Mapped[int] = mapped_column(Integer, default=0)
    with_issues: Mapped[int] = mapped_column(Integer, default=0)
    cannot_decide: Mapped[int] = mapped_column(Integer, default=0)
    # Problem codes, e.g. ["wrong_financial_year:income_certificate", "missing_document:aadhaar"]
    issues: Mapped[list[str]] = mapped_column(JSON, default=list)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    channel: Mapped[str] = mapped_column(String(20))  # console | smtp
    subject: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20))  # sent | failed
    recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Same key = same message: reminders are not sent twice.
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)


class NotificationPref(Base):
    __tablename__ = "notification_prefs"
    __table_args__ = (UniqueConstraint("user_id", "kind", name="uq_notification_pref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))


class OperatorSession(TimestampMixin, Base):
    __tablename__ = "operator_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # The walk-in citizen's temporary account; deleted (with all data) at the end.
    citizen_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
