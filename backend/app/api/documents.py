"""Student documents + consent (SPEC F1-F3, §9).

* Consent first: uploading needs the "check" consent (DPDP: consent per purpose).
* Upload: size limit, type sniffing, quality check (a blurry photo gets a 422 with
  the reasons, and nothing is stored), then a background OCR + extraction job.
* A user only ever sees their OWN documents (404 for anyone else's, so even the
  existence of a document id is not revealed). Institutes never see raw documents.
"""

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi import status as http
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consistency.checker import ConsistencyReport
from app.consistency.service import user_report
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.documents.ai_reader import ai_configured
from app.documents.extract import DOC_FIELDS, DOCUMENT_ONLY_FIELDS
from app.documents.normalize import normalise
from app.documents.pipeline import (
    DocumentError,
    change_type,
    check_upload,
    create_document,
    delete_document,
    page_image,
)
from app.jobs.tasks import process_document_task
from app.llm.gemini_gate import AI_CLOUD_TEXT_VERSION, ai_cloud_consent_ok, gemini_gate
from app.models import CONSENT_PURPOSES, Consent, Document, ExtractedField, Role, User
from app.models.base import utcnow
from app.results.changes import WhatChanged, take_snapshot, what_changed
from app.rules.registry import load_registry

router = APIRouter(prefix="/api", tags=["documents"])
student = require_roles(Role.STUDENT)
CONSENT_TEXT_VERSION = "v1"


def text_version_for(purpose: str) -> str:
    """The consent text version shown for a purpose ("ai_cloud" was reworded in J1)."""
    return AI_CLOUD_TEXT_VERSION if purpose == "ai_cloud" else CONSENT_TEXT_VERSION


# ------------------------------------------------------------------ consent


class ConsentIn(BaseModel):
    purpose: str
    granted: bool


class ConsentOut(BaseModel):
    purpose: str
    granted: bool
    text_version: str
    updated_at: datetime | None


def active_consent(db: Session, user_id: int, purpose: str) -> Consent | None:
    return db.scalar(
        select(Consent)
        .where(Consent.user_id == user_id, Consent.purpose == purpose, Consent.revoked_at.is_(None))
        .order_by(Consent.id.desc())
    )


@router.get("/consents", response_model=list[ConsentOut])
def list_consents(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ConsentOut]:
    out = []
    for purpose in CONSENT_PURPOSES:
        row = active_consent(db, user.id, purpose)
        out.append(
            ConsentOut(
                purpose=purpose,
                # An "ai_cloud" consent on an older text no longer counts: asked again.
                granted=bool(row and row.granted)
                and (purpose != "ai_cloud" or ai_cloud_consent_ok(row)),
                text_version=row.text_version if row else text_version_for(purpose),
                updated_at=row.created_at if row else None,
            )
        )
    return out


class DocAiStatus(BaseModel):
    available: bool  # the server can use Gemini (configured + key present); never the key
    vision: bool
    consented: bool  # this student allowed it ("ai_cloud" consent on the current text)
    # Every data-use gate passes (tier, consent, confirmed age 18+), so Gemini will be used.
    allowed: bool = False
    reason: str = "not_configured"  # "ok" or the first failed gate (app/llm/gemini_gate.py)


@router.get("/doc-ai", response_model=DocAiStatus)
def doc_ai_status(user: User = Depends(student), db: Session = Depends(get_db)) -> DocAiStatus:
    from app.core.config import get_settings  # noqa: PLC0415

    row = active_consent(db, user.id, "ai_cloud")
    gate = gemini_gate(db, user.id)
    return DocAiStatus(
        available=ai_configured(),
        vision=get_settings().doc_ai_vision,
        consented=ai_cloud_consent_ok(row),
        allowed=gate.allowed,
        reason=gate.reason,
    )


@router.post("/consents", response_model=ConsentOut)
def set_consent(
    body: ConsentIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConsentOut:
    """Give or withdraw consent for one purpose. History is kept (old rows revoked)."""
    if body.purpose not in CONSENT_PURPOSES:
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, "unknown_purpose")
    old = active_consent(db, user.id, body.purpose)
    if old is not None:
        old.revoked_at = utcnow()
    row = Consent(
        user_id=user.id,
        purpose=body.purpose,
        granted=body.granted,
        text_version=text_version_for(body.purpose),
    )
    db.add(row)
    record(
        db,
        "consent.grant" if body.granted else "consent.withdraw",
        actor_user_id=user.id,
        target=body.purpose,
        request=request,
    )
    db.commit()
    return ConsentOut(
        purpose=row.purpose,
        granted=row.granted,
        text_version=row.text_version,
        updated_at=row.created_at,
    )


# ------------------------------------------------------------------ documents


class FieldOut(BaseModel):
    id: int
    name: str
    value: Any
    raw_text: str | None
    confidence: float
    page: int
    bbox: list[float] | None
    method: str
    user_edited: bool
    original_value: Any


class PageOut(BaseModel):
    page: int
    width: int
    height: int


class DocumentOut(BaseModel):
    id: int
    status: str
    doc_type: str | None
    type_confidence: float
    type_method: str | None
    source: str
    trust: str
    filename: str | None
    mime: str
    page_count: int
    quality: dict[str, Any] | None
    preprocess_steps: list[str] | None
    extract_method: str | None
    # Which reader ran (local / gemini), vision or not, and why it fell back, if it did.
    extract_info: dict[str, Any] | None
    # Fields this document type usually provides that were not found (the student can type them).
    missing_fields: list[str]
    qr: dict[str, Any] | None
    confirmed: bool
    error: str | None
    image_available: bool
    created_at: datetime
    raw_expires_at: datetime | None
    pages: list[PageOut]
    fields: list[FieldOut]
    # An older upload of this student with exactly the same file (same SHA-256), if any.
    duplicate_of: int | None = None
    # Only in the answer to "confirm": what the re-run rule engine changed (Step 6).
    what_changed: WhatChanged | None = None


def expected_fields(doc_type: str | None) -> list[str]:
    """Profile-level field names a document type provides ("course" -> level + stream)."""
    out: list[str] = []
    for name in DOC_FIELDS.get(doc_type or "", []):
        if name in DOCUMENT_ONLY_FIELDS:  # optional, not asked for
            continue
        out += ["course_level", "course_stream"] if name == "course" else [name]
    return out


def missing_fields(doc: Document) -> list[str]:
    if doc.status != "ready":
        return []
    have = {f.name for f in doc.fields if f.value is not None}
    return [name for name in expected_fields(doc.doc_type) if name not in have]


def document_out(doc: Document) -> DocumentOut:
    pages = [PageOut(page=p["page"], width=p["width"], height=p["height"]) for p in doc.ocr or []]
    return DocumentOut(
        id=doc.id,
        status=doc.status,
        doc_type=doc.doc_type,
        type_confidence=doc.type_confidence,
        type_method=doc.type_method,
        source=doc.source,
        trust=doc.trust,
        filename=doc.filename,
        mime=doc.mime,
        page_count=doc.page_count,
        quality=doc.quality,
        preprocess_steps=doc.preprocess_steps,
        extract_method=doc.extract_method,
        extract_info=doc.extract_info,
        missing_fields=missing_fields(doc),
        qr=doc.qr,
        confirmed=doc.confirmed,
        error=doc.error,
        image_available=doc.storage_path is not None,
        created_at=doc.created_at,
        raw_expires_at=doc.raw_expires_at,
        pages=pages,
        fields=[FieldOut.model_validate(f, from_attributes=True) for f in doc.fields],
    )


def own_document(db: Session, user: User, doc_id: int) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(http.HTTP_404_NOT_FOUND, "document_not_found")
    return doc


def _error(exc: DocumentError, extra: dict[str, Any] | None = None) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, **(extra or {})})


@router.post("/documents", response_model=DocumentOut, status_code=http.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    source: str = Form("upload"),
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> DocumentOut:
    if active_consent(db, user.id, "check") is None:
        raise HTTPException(http.HTTP_403_FORBIDDEN, {"code": "consent_required"})
    if source not in ("upload", "camera"):
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "bad_source"})
    doc = store_upload(db, user.id, await file.read(), file.filename, source)
    record(
        db, "document.upload", actor_user_id=user.id, target=f"document:{doc.id}", request=request
    )
    db.commit()
    process_document_task.delay(doc.id)  # local mode: runs now, in this process
    db.refresh(doc)
    return document_out(doc)


def store_upload(
    db: Session, user_id: int, data: bytes, filename: str | None, source: str
) -> Document:
    """Check type/size/quality and store the encrypted file (also used by operator mode)."""
    try:
        mime, quality = check_upload(data)
    except DocumentError as exc:
        raise _error(exc) from exc
    if quality is not None and not quality.ok:
        # Clear message per problem ("Too blurry, hold steady"); nothing is stored.
        raise HTTPException(
            http.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "quality_failed", "quality": quality.to_json()},
        )
    return create_document(
        db, user_id=user_id, data=data, mime=mime, filename=filename, source=source, quality=quality
    )


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    user: User = Depends(student), db: Session = Depends(get_db)
) -> list[DocumentOut]:
    docs = db.scalars(
        select(Document).where(Document.user_id == user.id).order_by(Document.id.desc())
    ).all()
    # Same file uploaded twice (same SHA-256): point the newer copy at the older one, so the
    # student can delete the extra copy instead of confirming the same certificate twice.
    first: dict[str, int] = {}
    for d in sorted(docs, key=lambda d: d.id):
        first.setdefault(d.sha256, d.id)
    out = []
    for d in docs:
        item = document_out(d)
        if first[d.sha256] != d.id:
            item.duplicate_of = first[d.sha256]
        out.append(item)
    return out


@router.get("/documents/{doc_id}", response_model=DocumentOut)
def get_document(
    doc_id: int, user: User = Depends(student), db: Session = Depends(get_db)
) -> DocumentOut:
    return document_out(own_document(db, user, doc_id))


@router.get("/documents/{doc_id}/pages/{page}")
def get_page_image(
    doc_id: int, page: int, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    doc = own_document(db, user, doc_id)
    try:
        data, media_type = page_image(doc, page)
    except DocumentError as exc:
        raise _error(exc) from exc
    return Response(data, media_type=media_type, headers={"Cache-Control": "no-store"})


class TypeIn(BaseModel):
    doc_type: str


@router.patch("/documents/{doc_id}", response_model=DocumentOut)
def set_document_type(
    doc_id: int, body: TypeIn, user: User = Depends(student), db: Session = Depends(get_db)
) -> DocumentOut:
    """The user corrects a wrong document type; fields are extracted again."""
    doc = own_document(db, user, doc_id)
    if body.doc_type not in DOC_FIELDS:
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "unknown_type"})
    try:
        change_type(db, doc, body.doc_type)
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    db.refresh(doc)
    return document_out(doc)


@router.post("/documents/{doc_id}/reread", response_model=DocumentOut)
def reread_document(
    doc_id: int, user: User = Depends(student), db: Session = Depends(get_db)
) -> DocumentOut:
    """Re-run extraction on an existing document (e.g. after enabling AI consent)."""
    doc = own_document(db, user, doc_id)
    keep_type = doc.doc_type if doc.type_method == "user" else None
    try:
        change_type(db, doc, keep_type)
    except DocumentError as exc:
        raise _error(exc) from exc
    db.commit()
    db.refresh(doc)
    return document_out(doc)


class FieldEdit(BaseModel):
    value: str  # as the user typed it; normalised like OCR text ("2,40,000" -> 240000)


def _normalise_edited_field(name: str, raw: str) -> Any:
    if name in ("course_level", "course_stream"):
        return raw.strip().lower() or None  # chosen from a list in the UI
    value = normalise(name, raw)
    if name == "certificate_number" and isinstance(value, str):
        import re

        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9\-/.\s]{2,39}$", value.strip()):
            return None
        return value.strip()
    return value


def edit_field_for_user(
    db: Session, user: User, doc_id: int, field_id: int, body: FieldEdit
) -> DocumentOut:
    doc = own_document(db, user, doc_id)
    item = db.get(ExtractedField, field_id)
    if item is None or item.document_id != doc.id:
        raise HTTPException(http.HTTP_404_NOT_FOUND, "field_not_found")
    value = _normalise_edited_field(item.name, body.value)
    if value is None:
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "invalid_value"})
    if not item.user_edited:
        item.original_value = item.value  # keep what the OCR read, for the audit trail
    item.value, item.user_edited, item.method = value, True, "user"
    doc.confirmed = False
    db.commit()
    db.refresh(doc)
    return document_out(doc)


@router.patch("/documents/{doc_id}/fields/{field_id}", response_model=DocumentOut)
def edit_field(
    doc_id: int,
    field_id: int,
    body: FieldEdit,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> DocumentOut:
    return edit_field_for_user(db, user, doc_id, field_id, body)


class FieldAdd(BaseModel):
    name: str
    value: str  # typed by the student; normalised like OCR text


def add_field_for_user(
    db: Session, user: User, doc_id: int, body: FieldAdd
) -> DocumentOut:
    doc = own_document(db, user, doc_id)
    if doc.status != "ready":
        raise HTTPException(http.HTTP_409_CONFLICT, {"code": "not_ready"})
    if body.name not in expected_fields(doc.doc_type):
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "unknown_field"})
    value = _normalise_edited_field(body.name, body.value)
    spec = load_registry().get(body.name)  # e.g. course_level must be one of its values
    if value is None or (spec is not None and not spec.accepts(value)):
        raise HTTPException(http.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "invalid_value"})
    existing = next((f for f in doc.fields if f.name == body.name), None)
    if existing is not None:  # present but unreadable (value None): fill it in
        existing.original_value = existing.value
        existing.value, existing.user_edited, existing.method = value, True, "user"
    else:
        doc.fields.append(
            ExtractedField(
                name=body.name,
                value=value,
                raw_text=None,
                confidence=1.0,
                page=1,
                bbox=None,
                method="user",
                user_edited=True,
            )
        )
    doc.confirmed = False
    db.commit()
    db.refresh(doc)
    return document_out(doc)


@router.post("/documents/{doc_id}/fields", response_model=DocumentOut)
def add_field(
    doc_id: int, body: FieldAdd, user: User = Depends(student), db: Session = Depends(get_db)
) -> DocumentOut:
    """The reader did not find a value the document type provides: the student types it,
    looking at the document. It is marked as typed (method "user"), never as read."""
    return add_field_for_user(db, user, doc_id, body)


def confirm_document_for_user(db: Session, user: User, doc_id: int) -> DocumentOut:
    doc = own_document(db, user, doc_id)
    if doc.status != "ready":
        raise HTTPException(http.HTTP_409_CONFLICT, {"code": "not_ready"})
    today = date.today()
    before = take_snapshot(db, user.id, today)
    doc.confirmed = True
    db.commit()
    db.refresh(doc)
    out = document_out(doc)
    out.what_changed = what_changed(before, take_snapshot(db, user.id, today))
    return out


@router.post("/documents/{doc_id}/confirm", response_model=DocumentOut)
def confirm_document(
    doc_id: int, user: User = Depends(student), db: Session = Depends(get_db)
) -> DocumentOut:
    """The student checked the values (rule 3: nothing AI-read is used unreviewed)."""
    return confirm_document_for_user(db, user, doc_id)


@router.delete("/documents/{doc_id}", status_code=http.HTTP_204_NO_CONTENT)
def remove_document(
    doc_id: int, request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    doc = own_document(db, user, doc_id)
    delete_document(db, doc)
    record(
        db, "document.delete", actor_user_id=user.id, target=f"document:{doc_id}", request=request
    )
    db.commit()
    return Response(status_code=http.HTTP_204_NO_CONTENT)


@router.delete("/documents", status_code=http.HTTP_204_NO_CONTENT)
def remove_all_documents(
    request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    """'Delete my data' for documents (SPEC §9): every file and extracted field."""
    docs = db.scalars(select(Document).where(Document.user_id == user.id)).all()
    for doc in docs:
        delete_document(db, doc)
    record(
        db,
        "document.delete_all",
        actor_user_id=user.id,
        details={"count": len(docs)},
        request=request,
    )
    db.commit()
    return Response(status_code=http.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ consistency


@router.get("/consistency", response_model=ConsistencyReport)
def consistency(
    as_of: date | None = None, user: User = Depends(student), db: Session = Depends(get_db)
) -> ConsistencyReport:
    """Cross-document check (SPEC F4): mismatches, validity problems and the verified
    profile (one value per field, from the most trusted document)."""
    return user_report(db, user.id, as_of)
