"""Citizen document pipeline (SPEC F1-F2):

upload checks (size, file-type sniffing, image quality) -> encrypted storage ->
background job: preprocess -> OCR with boxes -> classify -> extract fields.

The original file is deleted after DOC_RAW_TTL_HOURS (`purge_expired`); the OCR
lines (Aadhaar masked) and the extracted fields stay until the user deletes them.
"""

import hashlib
import logging
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consistency.secure_qr import check_qr
from app.core.config import get_settings
from app.documents import storage
from app.documents.extract import ExtractionResult, default_client, extract_document
from app.documents.ocr import OcrPage, ocr_image, ocr_pdf, render_pdf_page
from app.documents.preprocess import preprocess, to_png
from app.documents.quality import QualityReport, check_quality, decode_image
from app.llm.client import LLMClient, db_call_logger
from app.models import Document, ExtractedField
from app.models.base import utcnow

logger = logging.getLogger(__name__)

# File types are recognised by their first bytes, never by the file name (SPEC §9).
MAGIC = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF-", "application/pdf"),
]


class DocumentError(Exception):
    """A user-facing refusal. `code` is an i18n key (documents.errors.<code>)."""

    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def sniff_mime(data: bytes) -> str | None:
    return next((mime for magic, mime in MAGIC if data.startswith(magic)), None)


def check_upload(data: bytes) -> tuple[str, QualityReport | None]:
    """Size + type + (for photos) quality. Raises DocumentError; nothing is stored."""
    if len(data) > get_settings().doc_max_mb * 1024 * 1024:
        raise DocumentError("too_large", 413)
    mime = sniff_mime(data)
    if mime is None:
        raise DocumentError("unsupported_type", 415)
    if mime == "application/pdf":
        return mime, None  # PDF pages are checked by OCR confidence instead
    try:
        report = check_quality(decode_image(data))
    except ValueError as exc:
        raise DocumentError("unreadable", 422) from exc
    return mime, report


def create_document(
    db: Session,
    *,
    user_id: int,
    data: bytes,
    mime: str,
    filename: str | None,
    source: str,
    quality: QualityReport | None,
) -> Document:
    settings = get_settings()
    doc = Document(
        user_id=user_id,
        status="processing",
        source=source,
        trust="medium",  # OCR'd upload (DigiLocker = high comes in Phase 8)
        filename=(filename or "")[:255] or None,
        mime=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_path=storage.save_encrypted(data),
        raw_expires_at=utcnow() + timedelta(hours=settings.doc_raw_ttl_hours),
        quality=quality.to_json() if quality else None,
        confirmed=False,
    )
    db.add(doc)
    db.flush()
    return doc


def _replace_fields(doc: Document, result: ExtractionResult) -> None:
    doc.doc_type = result.doc_type
    doc.type_confidence = result.type_confidence
    doc.type_method = result.type_method
    doc.extract_method = result.method
    doc.confirmed = False
    doc.fields.clear()
    for f in result.fields:
        doc.fields.append(
            ExtractedField(
                name=f.name,
                value=f.value,
                raw_text=f.raw_text,
                confidence=f.confidence,
                page=f.page,
                bbox=list(f.bbox),
                method=f.method,
                user_edited=False,
            )
        )


def process_document(db: Session, doc_id: int, client: LLMClient | None = None) -> Document:
    """The background job. Any failure is recorded on the document, not raised."""
    doc = db.get(Document, doc_id)
    if doc is None:
        raise ValueError(f"document {doc_id} not found")
    try:
        if doc.storage_path is None:
            raise DocumentError("image_expired")
        data = storage.load_decrypted(doc.storage_path)
        pages: list[OcrPage]
        image = None
        if doc.mime == "application/pdf":
            pages = ocr_pdf(data)
            doc.preprocess_steps = []
        else:
            image, steps = preprocess(decode_image(data))
            pages = [ocr_image(image)]
            doc.preprocess_steps = steps
            # Keep the CLEANED image (boxes are relative to it), drop the original.
            old_path = doc.storage_path
            doc.storage_path = storage.save_encrypted(to_png(image))
            doc.mime = "image/png"
            storage.delete_file(old_path)
        doc.page_count = len(pages)
        doc.ocr = [p.model_dump(mode="json") for p in pages]
        result = extract_document(
            pages,
            client or default_client(db_call_logger(db)),
            doc_type=doc.doc_type if doc.type_method == "user" else None,
        )
        _replace_fields(doc, result)
        doc.qr = qr_result(doc, image)
        doc.status, doc.error = "ready", None
    except Exception as exc:  # noqa: BLE001 (any failure is shown on the document)
        logger.exception("Document %s failed", doc_id)
        doc.status = "failed"
        doc.error = exc.code if isinstance(exc, DocumentError) else "processing_failed"
    db.commit()
    return doc


def qr_result(doc: Document, image: np.ndarray | None) -> dict[str, object] | None:
    """Aadhaar only: decode + verify the Secure QR and compare it with the printed
    values. Only the result is kept (SPEC F5). A QR problem never fails the upload."""
    if doc.doc_type != "aadhaar" or image is None:
        return None
    printed = {f.name: f.value for f in doc.fields}
    try:
        return check_qr(image, printed, get_settings().secure_qr_cert_path).to_json()
    except Exception:  # noqa: BLE001 (an unreadable QR is just "not verified")
        logger.exception("Secure QR check failed for document %s", doc.id)
        return {"found": True, "verified": False, "error": "qr_check_failed"}


def change_type(db: Session, doc: Document, doc_type: str, client: LLMClient | None = None) -> None:
    """The user corrects the document type: extract again from the stored OCR text
    (no new OCR needed). Their earlier field edits are dropped with the old type."""
    if not doc.ocr:
        raise DocumentError("not_ready", 409)
    pages = [OcrPage.model_validate(p) for p in doc.ocr]
    result = extract_document(
        pages, client or default_client(db_call_logger(db)), doc_type=doc_type
    )
    _replace_fields(doc, result)
    doc.qr = None  # the QR is checked on upload only (the image may be gone by now)


def page_image(doc: Document, page: int) -> tuple[bytes, str]:
    """(bytes, media type) of one page, decrypted, for the highlight view."""
    if doc.storage_path is None:
        raise DocumentError("image_expired", 410)
    if not 1 <= page <= max(doc.page_count, 1):
        raise DocumentError("page_not_found", 404)
    data = storage.load_decrypted(doc.storage_path)
    if doc.mime == "application/pdf":
        return render_pdf_page(data, page), "image/png"
    return data, doc.mime


def delete_document(db: Session, doc: Document) -> None:
    storage.delete_file(doc.storage_path)
    db.delete(doc)


def purge_expired(db: Session, now: datetime | None = None) -> int:
    """Delete original files older than the TTL (SPEC §9). Returns how many."""
    now = now or utcnow()
    docs = db.scalars(
        select(Document).where(Document.storage_path.is_not(None), Document.raw_expires_at < now)
    ).all()
    for doc in docs:
        storage.delete_file(doc.storage_path)
        doc.storage_path = None
    db.commit()
    return len(docs)
