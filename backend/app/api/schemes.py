"""Scheme catalog and eligibility preview endpoints."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.models import Role, Scheme, User
from app.rules.dsl import Benefit, LocalizedText, SchemeDSL
from app.rules.engine import SchemeResult, evaluate_all
from app.rules.profile import DocumentState, Profile
from app.rules.todo_check import find_todos
from app.schemes.versioning import latest_version, published_schemes, published_versions, to_dsl

router = APIRouter(prefix="/api", tags=["schemes"])


class SchemeSummary(BaseModel):
    scheme_id: str
    version: int
    name: LocalizedText
    synthetic: bool
    benefit: Benefit
    official_link: str | None


@router.get("/schemes", response_model=list[SchemeSummary])
def list_schemes(db: Session = Depends(get_db)) -> list[SchemeSummary]:
    """Published schemes only (SPEC §4: users only see published)."""
    return [
        SchemeSummary(
            scheme_id=s.scheme_id,
            version=s.version,
            name=s.name,
            synthetic=s.synthetic,
            benefit=s.benefit,
            official_link=s.official_link,
        )
        for s in published_schemes(db)
    ]


@router.get("/schemes/{scheme_id}", response_model=SchemeDSL)
def get_scheme(scheme_id: str, db: Session = Depends(get_db)) -> SchemeDSL:
    for row in published_versions(db):
        if row.dsl["scheme_id"] == scheme_id:
            return to_dsl(row)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "scheme_not_found")


class PreviewRequest(BaseModel):
    """Typed answers (trust=low). The real check uses document-derived values."""

    values: dict[str, object] = {}
    documents: list[DocumentState] = []
    as_of: date | None = None


@router.post("/eligibility/preview", response_model=list[SchemeResult])
def preview(
    body: PreviewRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchemeResult]:
    profile = Profile.from_plain(dict(body.values), body.documents, method="typed")
    return evaluate_all(published_schemes(db), profile, body.as_of)


class TodoReport(BaseModel):
    scheme_id: str
    version: int
    status: str
    todo_paths: list[str]


@router.get("/admin/todo-verify", response_model=list[TodoReport])
def todo_verify(
    _user: User = Depends(require_roles(Role.REVIEWER, Role.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> list[TodoReport]:
    """Every TODO_VERIFY_FROM_GR in the latest version of each scheme."""
    reports = []
    for scheme in db.scalars(select(Scheme).order_by(Scheme.scheme_id)):
        row = latest_version(db, scheme.scheme_id)
        if row is None:
            continue
        todos = find_todos(to_dsl(row))
        if todos:
            reports.append(
                TodoReport(
                    scheme_id=scheme.scheme_id,
                    version=row.version,
                    status=row.status,
                    todo_paths=todos,
                )
            )
    return reports
