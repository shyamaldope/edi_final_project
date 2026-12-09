"""Scheme catalog and eligibility preview endpoints."""

from datetime import date
from pathlib import Path
from typing import Any

import pymupdf
import yaml
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.models import Role, Scheme, Source, User
from app.monitoring.service import source_alerts
from app.rules.dsl import (
    ApplicationWindow,
    Benefit,
    CatalogueInfo,
    LocalizedText,
    SchemeDSL,
    Verification,
)
from app.rules.engine import SchemeResult, evaluate_all
from app.rules.profile import DocumentState, Profile
from app.rules.todo_check import find_todos
from app.schemes.catalog import INVENTORY_PATH
from app.schemes.versioning import latest_version, published_schemes, published_versions, to_dsl

router = APIRouter(prefix="/api", tags=["schemes"])


class SchemeSummary(BaseModel):
    scheme_id: str
    version: int
    name: LocalizedText
    synthetic: bool
    benefit: Benefit
    official_link: str | None
    department: str | None = None
    application_window: ApplicationWindow = ApplicationWindow()
    verification: Verification = Verification()
    catalogue: CatalogueInfo = CatalogueInfo()
    document_types: list[str] = []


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
            department=s.department,
            application_window=s.application_window,
            verification=s.verification,
            catalogue=s.catalogue,
            document_types=[d.type for d in s.required_documents],
        )
        for s in published_schemes(db)
    ]


class PendingScheme(BaseModel):
    """A real scheme found on an official portal whose rules are not verified yet."""

    key: str
    name: str
    portal: str
    department: str | None
    level: str | None
    url: str
    status: str
    window: str | None


@router.get("/schemes-pending", response_model=list[PendingScheme])
def pending_schemes() -> list[PendingScheme]:
    """Official schemes we know about but have not verified yet (scheme inventory).
    Students see them as "rules not verified yet - check the official page"; the
    app never shows an eligibility result for them."""
    inventory = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))
    return [
        PendingScheme(
            key=str(e["key"]),
            name=e["name"],
            portal=e.get("portal", "MahaDBT"),
            department=e.get("department"),
            level=e.get("level"),
            url=e["url"],
            status=e["status"],
            window=e.get("window"),
        )
        for e in inventory["schemes"]
        if e["status"] in ("awaiting_source", "incomplete") and e.get("url")
    ]


class SourceAlert(BaseModel):
    title: str
    detected_at: str


@router.get("/schemes/{scheme_id}/alerts", response_model=list[SourceAlert])
def scheme_alerts(scheme_id: str, db: Session = Depends(get_db)) -> list[SourceAlert]:
    """Open 'official page changed' warnings: the rules are being re-checked."""
    return [
        SourceAlert(title=e.title, detected_at=e.created_at.isoformat())
        for e in source_alerts(db, scheme_id)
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


# ------------------------------------------------------------------ GR source pages


def _cited_quotes(dsl: SchemeDSL, doc_id: str, page: int) -> list[str]:
    """Quotes of a published scheme that cite this GR page (rules + documents)."""
    found: list[str] = []

    def walk(node: Any) -> None:
        source = getattr(node, "source", None)
        if source is not None and source.doc_id == doc_id and source.page == page:
            found.append(source.quote)
        for attr in ("all", "any"):
            for child in getattr(node, attr, None) or []:
                walk(child)
        if getattr(node, "not_", None) is not None:
            walk(node.not_)

    walk(dsl.criteria)
    for item in dsl.unmapped_conditions:
        if item.source and item.source.doc_id == doc_id and item.source.page == page:
            found.append(item.source.quote)
    return found


@router.get("/sources/{doc_id}/pages/{page}")
def source_page(
    doc_id: str, page: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Response:
    """PNG of a GR page cited by a PUBLISHED scheme, with the cited quotes
    highlighted (SPEC F6: every rule links to its GR quote and page). Drafts and
    uncited GRs are not shown to users."""
    schemes = [s for s in published_schemes(db) if any(x.doc_id == doc_id for x in s.sources)]
    if not schemes:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source_not_found")
    source = db.scalars(
        select(Source).where(Source.doc_id == doc_id).order_by(Source.id.desc())
    ).first()
    if source is None or source.mime != "application/pdf":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source_not_ingested")
    quotes = [q for s in schemes for q in _cited_quotes(s, doc_id, page)]
    with pymupdf.open(Path(source.storage_path)) as pdf:  # type: ignore[no-untyped-call]
        if not 1 <= page <= pdf.page_count:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "page_not_found")
        pdf_page = pdf[page - 1]
        for quote in quotes:
            for rect in pdf_page.search_for(quote[:120]):
                pdf_page.add_highlight_annot(rect)
        png = pdf_page.get_pixmap(dpi=110).tobytes("png")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
