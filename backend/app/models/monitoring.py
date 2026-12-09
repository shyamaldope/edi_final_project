"""Official-source monitoring (scheme discovery and update detection).

* `monitored_sources`: every official page / PDF we watch (scheme pages, scheme lists,
  guideline PDFs). Filled from backend/data/scheme_inventory.yaml and the real schemes.
* `source_events`: what a scan found (content changed, new scheme listed, fetch failed,
  manual check overdue). Each event stays open until an admin resolves it.
* `scan_runs`: one row per scan (scheduled, manual or from an uploaded copy).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class MonitoredSource(TimestampMixin, Base):
    __tablename__ = "monitored_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(120), unique=True)  # inventory key or doc_id
    name: Mapped[str] = mapped_column(String(400))
    url: Mapped[str] = mapped_column(String(1000))
    portal: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # scheme_page | listing | guideline_pdf | gr_pdf
    kind: Mapped[str] = mapped_column(String(20))
    scheme_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    inventory_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    # For listing pages: the scheme titles seen last time (to spot new schemes).
    last_items: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    events: Mapped[list["SourceEvent"]] = relationship(back_populates="source")


class SourceEvent(TimestampMixin, Base):
    __tablename__ = "source_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("monitored_sources.id", ondelete="CASCADE"), index=True
    )
    scan_id: Mapped[int | None] = mapped_column(
        ForeignKey("scan_runs.id", ondelete="SET NULL"), nullable=True
    )
    # first_snapshot | changed | new_item | removed_item | error | manual_check_due
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(500))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ingestion_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution: Mapped[str | None] = mapped_column(String(300), nullable=True)

    source: Mapped[MonitoredSource] = relationship(back_populates="events")


class ScanRun(Base):
    __tablename__ = "scan_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20))  # scheduled | manual | upload
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked: Mapped[int] = mapped_column(Integer, default=0)
    changed: Mapped[int] = mapped_column(Integer, default=0)
    new_items: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    manual_due: Mapped[int] = mapped_column(Integer, default=0)
