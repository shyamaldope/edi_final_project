"""Glue between the database documents and the consistency checker."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consistency.checker import ConsistencyReport, DocView, FieldView, check_documents
from app.models import Document
from app.rules.profile import SourceMethod


def field_method(
    doc: Document, name: str, user_edited: bool, read_by: str | None = None
) -> SourceMethod:
    """How a value was obtained, which sets its trust level (SPEC F4).

    `read_by` is the field's extraction method. A value Gemini read from the image only
    ("gemini_image": no OCR row backs it) is never above "ocr" (medium) trust, even on a
    PDF with a text layer."""
    if user_edited:
        return "typed"
    if doc.source == "digilocker":
        return "digilocker"
    qr = doc.qr or {}
    if qr.get("verified") and (qr.get("matches") or {}).get(name):
        return "qr"
    if read_by is not None and read_by.endswith("_image"):
        return "ocr"
    if doc.ocr and all(page.get("method") == "text_layer" for page in doc.ocr):
        return "pdf_text"
    return "ocr"


def doc_view(doc: Document) -> DocView:
    fields = {
        f.name: FieldView(
            name=f.name,
            value=f.value,
            field_id=f.id,
            page=f.page,
            bbox=f.bbox,
            method=field_method(doc, f.name, f.user_edited, f.method),
            raw=f.raw_text,
        )
        for f in doc.fields
    }
    warnings = [i["code"] for i in (doc.quality or {}).get("issues", []) if i["severity"] == "warn"]
    return DocView(
        id=doc.id,
        doc_type=doc.doc_type,
        fields=fields,
        quality_warnings=warnings,
        filename=doc.filename,
        confirmed=bool(doc.confirmed),
    )


def user_report(
    db: Session, user_id: int, as_of: date | None = None, expected_types: list[str] | None = None
) -> ConsistencyReport:
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user_id, Document.status == "ready")
        .order_by(Document.id)
    ).all()
    return check_documents([doc_view(d) for d in docs], as_of or date.today(), expected_types)
