"""Student results data (SPEC F6-F7).

* `ProfileAnswer`: a value the student typed because no document provides it
  (e.g. admission type). Typed values have LOW trust and never override a value
  read from a document.
* `RoadmapStep`: a fix-it step the student marked as done. The step stays visible
  ("done, waiting for the new document") until the re-check no longer finds the issue.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, utcnow


class ProfileAnswer(TimestampMixin, Base):
    __tablename__ = "profile_answers"
    __table_args__ = (UniqueConstraint("user_id", "field"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    value: Mapped[Any] = mapped_column(JSON)


class RoadmapStep(Base):
    __tablename__ = "roadmap_steps"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(120))  # e.g. "wrong_financial_year:income_certificate"
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
