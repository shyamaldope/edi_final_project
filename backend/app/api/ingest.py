"""GR ingestion endpoints (SPEC F15). Reviewers and super admins only.

Every endpoint stores the source, creates an ingestion job and starts it. In local
mode the job runs immediately; with Redis a Celery worker picks it up. The result is
a `needs_review` draft: nothing is published here.
"""

import io
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db, get_sessionmaker
from app.core.deps import require_roles
from app.ingestion import connectors
from app.ingestion.connectors import IngestError, RawDocument
from app.ingestion.pipeline import create_job, create_source, run_ingestion
from app.jobs.tasks import ingest_gr
from app.models import IngestionJob, Role, Source, User

router = APIRouter(prefix="/api/ingest", tags=["ingestion"])
# GR ingestion is an Admin task (the separate reviewer login is retired).
staff = require_roles(Role.SUPER_ADMIN)


class JobOut(BaseModel):
    id: int
    source_id: int
    doc_id: str
    scheme_id: str | None
    status: str
    step: str | None
    error: str | None
    model: str | None
    prompt_version: int | None
    from_cache: bool
    scheme_version_id: int | None
    created_at: datetime
    finished_at: datetime | None


class ChunkOut(BaseModel):
    idx: int
    page: int
    section: str | None
    lang: str
    text_method: str
    text: str


class SourceOut(BaseModel):
    id: int
    doc_id: str
    scheme_id: str | None
    title: str | None
    origin: str
    url: str | None
    filename: str | None
    sha256: str
    page_count: int
    lang: str | None
    synthetic: bool
    chunks: list[ChunkOut]


class UrlRequest(BaseModel):
    url: str
    doc_id: str | None = None
    scheme_id: str | None = None
    title: str | None = None


def job_out(job: IngestionJob) -> JobOut:
    return JobOut(
        id=job.id, source_id=job.source_id, doc_id=job.source.doc_id,
        scheme_id=job.source.scheme_id, status=job.status, step=job.step, error=job.error,
        model=job.model, prompt_version=job.prompt_version, from_cache=job.from_cache,
        scheme_version_id=job.scheme_version_id, created_at=job.created_at,
        finished_at=job.finished_at,
    )  # fmt: skip


def _start(
    db: Session, raw: RawDocument, user: User, request: Request, origin: str, **meta: Any
) -> IngestionJob:
    source = create_source(db, raw, origin=origin, user_id=user.id, **meta)
    job = create_job(db, source, user.id)
    record(
        db,
        "ingest.start",
        actor_user_id=user.id,
        target=source.doc_id,
        details={"origin": origin, "sha256": raw.sha256, "job_id": job.id},
        request=request,
    )
    db.commit()
    ingest_gr.delay(job.id)  # local mode: runs now, in this process
    db.refresh(job)
    return job


@router.post("/upload", response_model=JobOut, status_code=status.HTTP_201_CREATED)
async def upload_gr(
    request: Request,
    file: UploadFile = File(...),
    doc_id: str | None = Form(None),
    scheme_id: str | None = Form(None),
    title: str | None = Form(None),
    synthetic: bool = Form(False),
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> JobOut:
    try:
        raw = connectors.from_upload(await file.read(), file.filename)
    except IngestError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    job = _start(db, raw, user, request, "upload", doc_id=doc_id, scheme_id=scheme_id,
                 title=title, synthetic=synthetic)  # fmt: skip
    return job_out(job)


class BulkFileError(BaseModel):
    filename: str
    reason: str


class BulkIngestOut(BaseModel):
    queued: int
    failed: int
    job_ids: list[int]
    errors: list[BulkFileError]


def _run_bulk_jobs_in_thread(job_ids: list[int]) -> None:
    with get_sessionmaker()() as worker_db:
        for jid in job_ids:
            run_ingestion(worker_db, jid)


@router.post("/bulk", response_model=BulkIngestOut, status_code=status.HTTP_201_CREATED)
async def bulk_upload_grs(
    request: Request,
    files: list[UploadFile] = File(...),
    synthetic: bool = Form(False),
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> BulkIngestOut:
    """Bulk ingest multiple GR files (PDF, TXT, or .zip containing PDFs/TXTs)."""
    expanded: list[tuple[str, bytes]] = []
    errors: list[BulkFileError] = []

    for f in files:
        fname = f.filename or "upload"
        data = await f.read()
        if fname.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        inner_name = Path(info.filename).name
                        if not inner_name or inner_name.startswith("."):
                            continue
                        expanded.append((inner_name, zf.read(info)))
            except zipfile.BadZipFile:
                errors.append(BulkFileError(filename=fname, reason="invalid_zip"))
        else:
            expanded.append((fname, data))

    job_ids: list[int] = []
    for fname, data in expanded:
        try:
            raw = connectors.from_upload(data, fname)
        except IngestError as exc:
            errors.append(BulkFileError(filename=fname, reason=str(exc)))
            continue
        source = create_source(db, raw, origin="upload", user_id=user.id, synthetic=synthetic)
        job = create_job(db, source, user.id)
        job_ids.append(job.id)

    record(
        db,
        "ingest.bulk_start",
        actor_user_id=user.id,
        target=f"count:{len(job_ids)}",
        details={"queued": len(job_ids), "failed": len(errors)},
        request=request,
    )
    db.commit()

    settings = get_settings()
    if job_ids:
        if settings.redis_url:
            for jid in job_ids:
                ingest_gr.delay(jid)
        elif settings.app_env == "test":
            for jid in job_ids:
                run_ingestion(db, jid)
        else:
            threading.Thread(
                target=_run_bulk_jobs_in_thread, args=(list(job_ids),), daemon=True
            ).start()

    return BulkIngestOut(
        queued=len(job_ids),
        failed=len(errors),
        job_ids=job_ids,
        errors=errors,
    )


@router.post("/url", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def ingest_url(
    body: UrlRequest,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> JobOut:
    try:
        raw = connectors.from_url(body.url)
    except IngestError as exc:
        record(db, "ingest.refused", actor_user_id=user.id, target=body.url[:200],
               details={"reason": str(exc)}, request=request)  # fmt: skip
        db.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    job = _start(db, raw, user, request, "url", doc_id=body.doc_id, scheme_id=body.scheme_id,
                 title=body.title)  # fmt: skip
    return job_out(job)


@router.post("/csv", response_model=list[JobOut], status_code=status.HTTP_201_CREATED)
async def ingest_csv(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> list[JobOut]:
    """Bulk import. Each row's `location` must be a URL (local files: CLI only)."""
    try:
        rows = connectors.parse_csv((await file.read()).decode("utf-8-sig"))
    except (IngestError, UnicodeDecodeError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    jobs = []
    for row in rows:
        try:
            raw = connectors.load_csv_row(row, import_dir=None)
        except IngestError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
        jobs.append(
            _start(
                db,
                raw,
                user,
                request,
                "csv",
                doc_id=row.doc_id,
                scheme_id=row.scheme_id,
                title=row.title,
                synthetic=row.synthetic,
            )
        )
    return [job_out(j) for j in jobs]


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(_: User = Depends(staff), db: Session = Depends(get_db)) -> list[JobOut]:
    jobs = db.scalars(select(IngestionJob).order_by(IngestionJob.id.desc()).limit(200))
    return [job_out(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, _: User = Depends(staff), db: Session = Depends(get_db)) -> JobOut:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job_out(job)


@router.get("/sources/{source_id}", response_model=SourceOut)
def get_source(
    source_id: int, _: User = Depends(staff), db: Session = Depends(get_db)
) -> SourceOut:
    source = db.get(Source, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    return SourceOut(
        id=source.id, doc_id=source.doc_id, scheme_id=source.scheme_id, title=source.title,
        origin=source.origin, url=source.url, filename=source.filename, sha256=source.sha256,
        page_count=source.page_count, lang=source.lang, synthetic=source.synthetic,
        chunks=[ChunkOut(idx=c.idx, page=c.page, section=c.section, lang=c.lang,
                         text_method=c.text_method, text=c.text) for c in source.chunks],
    )  # fmt: skip
