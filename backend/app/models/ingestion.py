"""GR ingestion tables (SPEC §11: sources, source_chunks, ingestion_jobs).

* `sources`: one row per fetched/uploaded GR file (identified by its SHA-256 hash).
* `source_chunks`: the GR text split by section heading, with page + embedding.
  The embedding is stored as JSON (works on SQLite and PostgreSQL); Phase 7 adds a
  pgvector column for fast search on PostgreSQL.
* `ingestion_jobs`: one run of the pipeline (parse -> chunk -> embed -> extract ->
  draft). The LLM's raw extraction is kept here so it can be audited and reused
  (cache by file hash, SPEC §7 cost control).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(120), index=True)
    scheme_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    origin: Mapped[str] = mapped_column(String(20))  # upload | url | csv
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    filename: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_path: Mapped[str] = mapped_column(String(500))
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    lang: Mapped[str | None] = mapped_column(String(10), nullable=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    chunks: Mapped[list["SourceChunk"]] = relationship(
        back_populates="source", order_by="SourceChunk.idx", cascade="all, delete-orphan"
    )


class SourceChunk(Base):
    __tablename__ = "source_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    page: Mapped[int] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    lang: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text)
    text_method: Mapped[str] = mapped_column(String(20))  # text_layer | ocr
    embedding: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)

    source: Mapped[Source] = relationship(back_populates="chunks")


class IngestionJob(TimestampMixin, Base):
    __tablename__ = "ingestion_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    # queued -> running -> done | failed
    status: Mapped[str] = mapped_column(String(20), index=True, default="queued")
    step: Mapped[str | None] = mapped_column(String(30), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Second, independent extraction for validation layer 5 (self-consistency).
    extraction_second: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    from_cache: Mapped[bool] = mapped_column(Boolean, default=False)
    scheme_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("scheme_versions.id", ondelete="SET NULL"), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    source: Mapped[Source] = relationship()
