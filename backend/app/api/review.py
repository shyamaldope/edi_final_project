"""Review queue + publishing endpoints (SPEC F15 reviewer UI, §5). Reviewer / super admin.

The reviewer sees the GR page (with the quoted sentences highlighted) next to the
extracted rules and their validation flags, decides approve / edit / reject per rule,
then publishes. Publishing still refuses any TODO_VERIFY_FROM_GR value.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.models import IngestionJob, ReviewTask, Role, Scheme, SchemeVersion, Source, User
from app.review.service import (
    ReviewError,
    apply_decisions,
    publish_task,
    reject_task,
)
from app.schemes.versioning import PublishError, rollback

router = APIRouter(prefix="/api", tags=["review"])
# Scheme rule review happens in the Admin workspace (the separate reviewer login is retired).
staff = require_roles(Role.SUPER_ADMIN)


class TaskSummary(BaseModel):
    id: int
    scheme_id: str
    scheme_name: str
    version: int
    status: str
    confidence: float
    errors: int
    warnings: int
    synthetic: bool
    has_changes: bool
    created_at: datetime


class TaskDetail(TaskSummary):
    dsl: dict[str, Any]
    validation: dict[str, Any]
    diff: dict[str, Any]
    source_id: int | None
    source_pages: int
    source_mime: str | None
    approved_version_id: int | None
    comment: str | None


class DecisionRequest(BaseModel):
    decisions: dict[str, str]  # rule_id -> "approve" | "reject"
    edits: dict[str, dict[str, Any]] = {}
    benefit_amount: int | float | None = None
    benefit_verified: bool = False
    comment: str | None = None


class CommentRequest(BaseModel):
    comment: str | None = None


class RollbackRequest(BaseModel):
    version: int


class VersionOut(BaseModel):
    version: int
    status: str
    created_at: datetime
    published_at: datetime | None
    notes: str | None


def _summary(task: ReviewTask) -> dict[str, Any]:
    flags = task.validation.get("flags", [])
    dsl = task.version.dsl
    diff = task.diff or {}
    return {
        "id": task.id,
        "scheme_id": dsl["scheme_id"],
        "scheme_name": dsl["name"]["en"],
        "version": task.version.version,
        "status": task.status,
        "confidence": task.confidence,
        "errors": sum(1 for f in flags if f["severity"] == "error"),
        "warnings": sum(1 for f in flags if f["severity"] == "warn"),
        "synthetic": bool(dsl.get("synthetic")),
        "has_changes": any(diff.get(k) for k in ("added", "removed", "changed"))
        and not diff.get("first_version"),
        "created_at": task.created_at,
    }


def _task(db: Session, task_id: int) -> ReviewTask:
    task = db.get(ReviewTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review task not found")
    return task


def _source_text(db: Session, task: ReviewTask) -> str | None:
    source = db.get(Source, task.source_id) if task.source_id else None
    return "\n".join(c.text for c in source.chunks) if source else None


def _review_error(exc: ReviewError | PublishError) -> HTTPException:
    detail: Any = str(exc)
    if isinstance(exc, ReviewError) and exc.flags:
        detail = {"message": str(exc), "flags": exc.flags}
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail)


@router.get("/review/tasks", response_model=list[TaskSummary])
def list_tasks(
    status_filter: str | None = None, _: User = Depends(staff), db: Session = Depends(get_db)
) -> list[TaskSummary]:
    query = select(ReviewTask).order_by(ReviewTask.id.desc()).limit(200)
    if status_filter:
        query = query.where(ReviewTask.status == status_filter)
    return [TaskSummary(**_summary(t)) for t in db.scalars(query)]


@router.get("/review/tasks/{task_id}", response_model=TaskDetail)
def get_task(task_id: int, _: User = Depends(staff), db: Session = Depends(get_db)) -> TaskDetail:
    task = _task(db, task_id)
    source = db.get(Source, task.source_id) if task.source_id else None
    return TaskDetail(
        **_summary(task),
        dsl=task.version.dsl,
        validation=task.validation,
        diff=task.diff,
        source_id=task.source_id,
        source_pages=source.page_count if source else 0,
        source_mime=source.mime if source else None,
        approved_version_id=task.approved_version_id,
        comment=task.comment,
    )


@router.get("/review/tasks/{task_id}/pages/{page}")
def page_image(
    task_id: int, page: int, _: User = Depends(staff), db: Session = Depends(get_db)
) -> Response:
    """PNG of one GR page with every quote of this draft that sits on it highlighted."""
    task = _task(db, task_id)
    source = db.get(Source, task.source_id) if task.source_id else None
    if source is None or source.mime != "application/pdf":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No PDF for this task")
    quotes = _quotes_on_page(task.version.dsl, page)
    with pymupdf.open(Path(source.storage_path)) as doc:  # type: ignore[no-untyped-call]
        if not 1 <= page <= doc.page_count:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such page")
        pdf_page = doc[page - 1]
        for quote in quotes:
            for rect in pdf_page.search_for(quote[:120]):  # OCR pages have no text layer
                pdf_page.add_highlight_annot(rect)
        png = pdf_page.get_pixmap(dpi=110).tobytes("png")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


def _quotes_on_page(dsl: dict[str, Any], page: int) -> list[str]:
    quotes: list[str] = []

    def walk(node: dict[str, Any]) -> None:
        src = node.get("source") or {}
        if "field" in node and src.get("page") == page and src.get("quote"):
            quotes.append(src["quote"])
        for child in node.get("all", []) + node.get("any", []):
            walk(child)
        if "not" in node:
            walk(node["not"])

    walk(dsl["criteria"])
    for u in dsl.get("unmapped_conditions", []):
        src = u.get("source") or {}
        if src.get("page") == page:
            quotes.append(src["quote"])
    return quotes


@router.post("/review/tasks/{task_id}/decide", response_model=TaskDetail)
def decide(
    task_id: int,
    body: DecisionRequest,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> TaskDetail:
    task = _task(db, task_id)
    try:
        version, report = apply_decisions(
            db,
            task,
            decisions=body.decisions,
            edits=body.edits,
            benefit_amount=body.benefit_amount,
            benefit_verified=body.benefit_verified,
            reviewer_id=user.id,
            comment=body.comment,
            source_text=_source_text(db, task),
        )
    except ReviewError as exc:
        db.rollback()
        raise _review_error(exc) from exc
    record(
        db,
        "review.approve",
        actor_user_id=user.id,
        target=version.dsl["scheme_id"],
        details={
            "task_id": task.id,
            "version": version.version,
            "rejected": [r for r, d in body.decisions.items() if d == "reject"],
            "edited": sorted(body.edits),
        },
        request=request,
    )
    db.commit()
    return get_task(task_id, user, db)


@router.post("/review/tasks/{task_id}/reject", response_model=TaskDetail)
def reject(
    task_id: int,
    body: CommentRequest,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> TaskDetail:
    task = _task(db, task_id)
    try:
        reject_task(db, task, user.id, body.comment)
    except ReviewError as exc:
        raise _review_error(exc) from exc
    record(
        db,
        "review.reject",
        actor_user_id=user.id,
        target=task.version.dsl["scheme_id"],
        details={"task_id": task.id},
        request=request,
    )
    db.commit()
    return get_task(task_id, user, db)


@router.post("/review/tasks/{task_id}/publish", response_model=TaskDetail)
def publish_endpoint(
    task_id: int, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)
) -> TaskDetail:
    task = _task(db, task_id)
    try:
        version = publish_task(db, task, user.id, user.full_name)
    except (ReviewError, PublishError) as exc:
        db.rollback()
        raise _review_error(exc) from exc
    record(
        db,
        "scheme.publish",
        actor_user_id=user.id,
        target=version.dsl["scheme_id"],
        details={"task_id": task.id, "version": version.version},
        request=request,
    )
    db.commit()
    return get_task(task_id, user, db)


@router.get("/admin/schemes/{scheme_id}/versions", response_model=list[VersionOut])
def versions(
    scheme_id: str, _: User = Depends(staff), db: Session = Depends(get_db)
) -> list[VersionOut]:
    scheme = db.scalar(select(Scheme).where(Scheme.scheme_id == scheme_id))
    if scheme is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown scheme")
    rows = db.scalars(
        select(SchemeVersion)
        .where(SchemeVersion.scheme_pk == scheme.id)
        .order_by(SchemeVersion.version.desc())
    )
    return [
        VersionOut(
            version=r.version,
            status=r.status,
            created_at=r.created_at,
            published_at=r.published_at,
            notes=r.notes,
        )
        for r in rows
    ]


@router.post("/admin/schemes/{scheme_id}/rollback", response_model=VersionOut)
def rollback_endpoint(
    scheme_id: str,
    body: RollbackRequest,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> VersionOut:
    try:
        row = rollback(db, scheme_id, body.version, user.id, user.full_name)
    except PublishError as exc:
        db.rollback()
        raise _review_error(exc) from exc
    record(
        db,
        "scheme.rollback",
        actor_user_id=user.id,
        target=scheme_id,
        details={"to_version": body.version, "new_version": row.version},
        request=request,
    )
    db.commit()
    return VersionOut(
        version=row.version,
        status=row.status,
        created_at=row.created_at,
        published_at=row.published_at,
        notes=row.notes,
    )


@router.delete("/admin/schemes/{scheme_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scheme(
    scheme_id: str,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> None:
    scheme = db.scalar(select(Scheme).where(Scheme.scheme_id == scheme_id))
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="scheme_not_found")
    version_ids = list(
        db.scalars(select(SchemeVersion.id).where(SchemeVersion.scheme_pk == scheme.id)).all()
    )
    if version_ids:
        db.execute(
            update(IngestionJob)
            .where(IngestionJob.scheme_version_id.in_(version_ids))
            .values(scheme_version_id=None)
        )
        db.execute(
            update(ReviewTask)
            .where(ReviewTask.approved_version_id.in_(version_ids))
            .values(approved_version_id=None)
        )
        db.execute(delete(ReviewTask).where(ReviewTask.scheme_version_id.in_(version_ids)))
        db.execute(delete(SchemeVersion).where(SchemeVersion.id.in_(version_ids)))
    record(db, "scheme.deleted", actor_user_id=user.id, target=scheme_id, request=request)
    db.delete(scheme)
    db.commit()
