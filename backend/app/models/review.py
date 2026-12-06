"""Review queue (SPEC F15, §5): every extracted draft waits here for a human.

A task points at one `needs_review` scheme version and stores what the reviewer
needs: the validation flags, confidence scores, and the diff against the version
that is live now (so a changed GR shows exactly what changed).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.scheme import SchemeVersion


class ReviewTask(TimestampMixin, Base):
    __tablename__ = "review_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_version_id: Mapped[int] = mapped_column(
        ForeignKey("scheme_versions.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    # open -> approved -> published | rejected
    status: Mapped[str] = mapped_column(String(20), index=True, default="open")
    validation: Mapped[dict[str, Any]] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    diff: Mapped[dict[str, Any]] = mapped_column(JSON)
    approved_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("scheme_versions.id", ondelete="SET NULL"), nullable=True
    )
    decisions: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    version: Mapped[SchemeVersion] = relationship(foreign_keys=[scheme_version_id])
