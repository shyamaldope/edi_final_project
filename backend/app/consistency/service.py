"""Glue between the database documents and the consistency checker."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consistency.checker import ConsistencyReport, DocView, FieldView, check_documents
from app.models import Document
from app.rules.profile import SourceMethod


def field_method(doc: Document, name: str, user_edited: bool) -> SourceMethod:
    """How a value was obtained, which sets its trust level (SPEC F4)."""
    if user_edited:
        return "typed"
    if doc.source == "digilocker":
        return "digilocker"
    qr = doc.qr or {}
    if qr.get("verified") and (qr.get("matches") or {}).get(name):
        return "qr"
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
            method=field_method(doc, f.name, f.user_edited),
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
