"""Citizen documents (SPEC F1-F3, §9, §11).

* `Consent`: one row per purpose the user agreed to (DPDP: consent per purpose).
  Uploading needs the "check" consent.
* `Document`: one uploaded file. The original is stored ENCRYPTED and deleted after
  `DOC_RAW_TTL_HOURS`; the OCR lines (Aadhaar already masked) and fields stay
  until the user deletes the document.
* `ExtractedField`: one value read from a document, with its confidence and the
  box on the page it came from, so every value can be shown on the image (F3).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

# "ai_cloud": the student allows their document images/text to be sent to Google Gemini
# for reading (separate, optional consent: without it only the offline reader is used).
CONSENT_PURPOSES = ("check", "store_vault", "share_institute", "notifications", "ai_cloud")


class Consent(TimestampMixin, Base):
    __tablename__ = "consents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    granted: Mapped[bool] = mapped_column(Boolean, default=True)
    # The consent text version the user saw (so a changed text can be re-asked).
    text_version: Mapped[str] = mapped_column(String(20), default="v1")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # processing -> ready | failed ; "rejected" = failed the quality check
    status: Mapped[str] = mapped_column(String(20), default="processing", index=True)
    doc_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    type_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    type_method: Mapped[str | None] = mapped_column(String(20), nullable=True)  # keywords|llm|user
    source: Mapped[str] = mapped_column(String(20), default="upload")  # upload|camera|digilocker
    trust: Mapped[str] = mapped_column(String(10), default="medium")  # OCR = medium (SPEC F4)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    # Encrypted original; NULL once purged after the TTL.
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    quality: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    preprocess_steps: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    ocr: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)  # OcrPage dumps
    extract_method: Mapped[str | None] = mapped_column(String(20), nullable=True)  # regex|llm
    # Aadhaar Secure QR result only (found/verified/which fields match), never the
    # decoded data (SPEC F5).
    qr: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Which reader ran: {"reader": "gemini"|"local", "vision": bool, "fallback": code|None,
    # "language": ..., "readable": bool}. Shown to the student; never used for eligibility.
    extract_info: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    fields: Mapped[list["ExtractedField"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="ExtractedField.id"
    )


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(50))  # e.g. "annual_family_income", "name"
    value: Mapped[Any] = mapped_column(JSON, nullable=True)  # normalised (int, "SC", "2005-06-15")
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # as printed (masked)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    page: Mapped[int] = mapped_column(Integer, default=1)
    bbox: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)  # page fractions
    method: Mapped[str] = mapped_column(String(20), default="regex")  # regex|llm|user
    user_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    original_value: Mapped[Any] = mapped_column(JSON, nullable=True)  # before the user edit

    document: Mapped[Document] = relationship(back_populates="fields")
