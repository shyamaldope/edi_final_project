"""Schemes and their versions (SPEC §4 statuses, §11 data model).

A scheme row is just an identity. All rules live in `scheme_versions.dsl` (JSON).
Every edit creates a new version; publishing archives the previous published one,
so we can always roll back and every result records which version it used.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Scheme(TimestampMixin, Base):
    __tablename__ = "schemes"

    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    versions: Mapped[list["SchemeVersion"]] = relationship(
        back_populates="scheme", order_by="SchemeVersion.version"
    )


class SchemeVersion(TimestampMixin, Base):
    __tablename__ = "scheme_versions"
    __table_args__ = (UniqueConstraint("scheme_pk", "version", name="uq_scheme_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_pk: Mapped[int] = mapped_column(ForeignKey("schemes.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    # draft -> needs_review -> approved -> published -> archived
    status: Mapped[str] = mapped_column(String(20), index=True)
    dsl: Mapped[dict[str, Any]] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    scheme: Mapped[Scheme] = relationship(back_populates="versions")
