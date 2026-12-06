"""Data rights for students (SPEC §9, DPDP Act 2023).

  GET    /api/me/export   everything we store about me, as one JSON file
  DELETE /api/me          delete my account and all my data (files included)

The export walks every table that has a `user_id` column, plus the fields read from
my documents, so a new table is included automatically. Secrets (password hash,
refresh-token ids) are left out. Aadhaar is already stored as the last 4 digits only.
"""

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import COOKIE_PATH, REFRESH_COOKIE
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.documents.pipeline import delete_document
from app.models import Base, Document, ExtractedField, Role, User

router = APIRouter(prefix="/api/me", tags=["privacy"])
student = require_roles(Role.STUDENT)
SKIP_TABLES = {"refresh_tokens"}  # only token ids: no value to the user, risky to hand out
SKIP_COLUMNS = {"password_hash", "storage_path"}  # secrets / server file paths


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date | datetime) else value


def _rows(db: Session, table: Any, column: Any, ids: list[int]) -> list[dict[str, Any]]:
    if not ids:
        return []
    result = db.execute(select(table).where(column.in_(ids))).mappings()
    return [{k: _plain(v) for k, v in row.items() if k not in SKIP_COLUMNS} for row in result]


def export_data(db: Session, user: User) -> dict[str, Any]:
    data: dict[str, Any] = {
        "about": "Everything this app stores about you. Synthetic demo data only.",
        "user": {
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role.value,
            "preferred_language": user.preferred_language,
            "created_at": _plain(user.created_at),
        },
    }
    for table in Base.metadata.sorted_tables:
        if "user_id" in table.c and table.name not in SKIP_TABLES:
            data[table.name] = _rows(db, table, table.c.user_id, [user.id])
    doc_ids = list(db.scalars(select(Document.id).where(Document.user_id == user.id)))
    fields = ExtractedField.__table__
    data["extracted_fields"] = _rows(db, fields, fields.c.document_id, doc_ids)
    return data


@router.get("/export")
def export(request: Request, user: User = Depends(student), db: Session = Depends(get_db)) -> Any:
    data = export_data(db, user)
    record(db, "privacy.export", actor_user_id=user.id, target=f"user:{user.id}", request=request)
    db.commit()
    return data


@router.delete("", status_code=204)
def delete_me(
    request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    """Files first (they live outside the database), then the account; the database
    deletes the rest through ON DELETE CASCADE. The audit row keeps no personal data."""
    for doc in db.scalars(select(Document).where(Document.user_id == user.id)).all():
        delete_document(db, doc)
    db.flush()
    record(
        db, "privacy.delete_account", actor_user_id=None, target=f"user:{user.id}", request=request
    )
    db.delete(user)
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
    return response
