"""A student's preparation of one scheme application (master prompt: application journey).

Two kinds of status are kept apart on purpose:
* `stage`: LOCAL progress inside this app (preparing -> approved by the student ->
  handed off to the official portal). The app sets it.
* `government_status`: what the OFFICIAL portal says. The app cannot read MahaDBT
  (CLAUDE.md rule 8), so this is only ever entered by the student, and the UI shows it
  as "reported by you". `official_reference` is also only ever typed by the student;
  the app never invents a reference number.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, utcnow

STAGES = ("preparing", "approved", "handed_off")
GOVERNMENT_STATUSES = (
    "not_reported",
    "submitted",
    "under_scrutiny",
    "returned_for_correction",
    "approved",
    "rejected",
    "disbursed",
)


class ApplicationRecord(TimestampMixin, Base):
    __tablename__ = "application_records"
    __table_args__ = (UniqueConstraint("user_id", "scheme_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scheme_id: Mapped[str] = mapped_column(String(80))
    scheme_version: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(20), default="preparing")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What the student confirmed (field -> value) when approving, for the audit trail.
    approved_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Editable draft fields entered in the application preparation form.
    draft_data: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    handed_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    official_reference: Mapped[str | None] = mapped_column(String(60))
    government_status: Mapped[str] = mapped_column(String(30), default="not_reported")
    government_status_note: Mapped[str | None] = mapped_column(Text)
    government_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # [{"at": iso, "event": "...", "detail": "..."}]: the student's own history
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
