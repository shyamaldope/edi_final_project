"""Official-source monitoring dashboard and actions (super admin + reviewer).

Nothing here publishes a scheme. A detected change becomes an ingestion job and a
review task; a reviewer approves it rule by rule before students see it.
"""

from datetime import datetime, timedelta
from typing import Any

import yaml
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.ingestion.connectors import IngestError
from app.jobs.tasks import ingest_gr
from app.models import (
    IngestionJob,
    MonitoredSource,
    ReviewTask,
    Role,
    ScanRun,
    SchemeVersion,
    SourceEvent,
    User,
)
from app.models.base import utcnow
from app.monitoring.service import (
    fetch_policy,
    notify_admins,
    resolve_event,
    run_scan,
    sync_sources,
    upload_copy,
)
from app.schemes.catalog import INVENTORY_PATH

router = APIRouter(prefix="/api/admin/monitoring", tags=["monitoring"])
# Source monitoring is an Admin task (the separate reviewer login is retired).
staff = require_roles(Role.SUPER_ADMIN)


class ScanOut(BaseModel):
    id: int
    trigger: str
    started_at: datetime
    finished_at: datetime | None
    checked: int
    changed: int
    new_items: int
    errors: int
    manual_due: int


class SourceOut(BaseModel):
    id: int
    key: str
    name: str
    url: str
    portal: str | None
    kind: str
    scheme_id: str | None
    inventory_status: str | None
    policy: str
    policy_reason: str | None
    last_checked_at: datetime | None
    last_changed_at: datetime | None
    last_error: str | None
    open_events: int


class EventOut(BaseModel):
    id: int
    source_id: int
    source_name: str
    source_url: str
    kind: str
    title: str
    detail: dict[str, Any] | None
    ingestion_job_id: int | None
    created_at: datetime
    resolved_at: datetime | None
    resolution: str | None


class Dashboard(BaseModel):
    last_scan: ScanOut | None
    sources_total: int
    sources_automatic: int
    sources_manual: int
    new_detected: int  # open "new scheme listed" events
    changed: int  # open "content changed" events
    pending_extractions: int  # ingestion jobs queued/running
    pending_validation: int  # review tasks waiting for a reviewer
    published_updates_30d: int  # scheme versions published in the last 30 days
    failed: int  # open fetch errors
    manual_due: int  # official sources overdue for a manual check
    coverage: dict[str, int]  # inventory entries by status
    recent_scans: list[ScanOut]


class ResolveIn(BaseModel):
    resolution: str = Field(min_length=3, max_length=300)


def _scan_out(s: ScanRun) -> ScanOut:
    return ScanOut.model_validate(s, from_attributes=True)


def _event_out(e: SourceEvent) -> EventOut:
    return EventOut(
        id=e.id,
        source_id=e.source_id,
        source_name=e.source.name,
        source_url=e.source.url,
        kind=e.kind,
        title=e.title,
        detail=e.detail,
        ingestion_job_id=e.ingestion_job_id,
        created_at=e.created_at,
        resolved_at=e.resolved_at,
        resolution=e.resolution,
    )


def _open_count(db: Session, kind: str) -> int:
    return (
        db.scalar(
            select(func.count(SourceEvent.id)).where(
                SourceEvent.kind == kind, SourceEvent.resolved_at.is_(None)
            )
        )
        or 0
    )


def coverage_counts() -> dict[str, int]:
    inventory = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    for entry in inventory["schemes"]:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    return counts


@router.get("", response_model=Dashboard)
def dashboard(_: User = Depends(staff), db: Session = Depends(get_db)) -> Dashboard:
    sync_sources(db)
    db.commit()
    sources = list(db.scalars(select(MonitoredSource)))
    automatic = sum(1 for s in sources if fetch_policy(s.url)[0] == "automatic")
    scans = list(db.scalars(select(ScanRun).order_by(ScanRun.id.desc()).limit(10)))
    since = utcnow() - timedelta(days=30)
    return Dashboard(
        last_scan=_scan_out(scans[0]) if scans else None,
        sources_total=len(sources),
        sources_automatic=automatic,
        sources_manual=len(sources) - automatic,
        new_detected=_open_count(db, "new_item"),
        changed=_open_count(db, "changed"),
        pending_extractions=db.scalar(
            select(func.count(IngestionJob.id)).where(
                IngestionJob.status.in_(["queued", "running"])
            )
        )
        or 0,
        pending_validation=db.scalar(
            select(func.count(ReviewTask.id)).where(ReviewTask.status == "open")
        )
        or 0,
        published_updates_30d=db.scalar(
            select(func.count(SchemeVersion.id)).where(SchemeVersion.published_at >= since)
        )
        or 0,
        failed=_open_count(db, "error"),
        manual_due=_open_count(db, "manual_check_due"),
        coverage=coverage_counts(),
        recent_scans=[_scan_out(s) for s in scans],
    )


@router.get("/sources", response_model=list[SourceOut])
def sources(_: User = Depends(staff), db: Session = Depends(get_db)) -> list[SourceOut]:
    rows = list(
        db.scalars(select(MonitoredSource).order_by(MonitoredSource.kind, MonitoredSource.name))
    )
    open_by_source: dict[int, int] = {
        source_id: count
        for source_id, count in db.execute(
            select(SourceEvent.source_id, func.count(SourceEvent.id))
            .where(SourceEvent.resolved_at.is_(None))
            .group_by(SourceEvent.source_id)
        ).all()
    }
    out = []
    for s in rows:
        policy, why = fetch_policy(s.url)
        out.append(
            SourceOut(
                id=s.id,
                key=s.key,
                name=s.name,
                url=s.url,
                portal=s.portal,
                kind=s.kind,
                scheme_id=s.scheme_id,
                inventory_status=s.inventory_status,
                policy=policy,
                policy_reason=why,
                last_checked_at=s.last_checked_at,
                last_changed_at=s.last_changed_at,
                last_error=s.last_error,
                open_events=open_by_source.get(s.id, 0),
            )
        )
    return out


@router.get("/events", response_model=list[EventOut])
def events(
    open_only: bool = True, _: User = Depends(staff), db: Session = Depends(get_db)
) -> list[EventOut]:
    query = select(SourceEvent).order_by(SourceEvent.id.desc()).limit(300)
    if open_only:
        query = query.where(SourceEvent.resolved_at.is_(None))
    return [_event_out(e) for e in db.scalars(query)]


def _queue_jobs(db: Session, scan_id: int) -> None:
    jobs = [
        e.ingestion_job_id
        for e in db.scalars(select(SourceEvent).where(SourceEvent.scan_id == scan_id))
        if e.ingestion_job_id
    ]
    for job_id in jobs:
        ingest_gr.delay(job_id)  # local mode: runs now


@router.post("/scan", response_model=ScanOut)
def scan_now(
    request: Request, user: User = Depends(staff), db: Session = Depends(get_db)
) -> ScanOut:
    scan = run_scan(db, trigger="manual")
    notify_admins(db, scan)
    record(
        db,
        "monitoring.scan",
        actor_user_id=user.id,
        target=str(scan.id),
        details={"checked": scan.checked, "changed": scan.changed},
        request=request,
    )
    db.commit()
    _queue_jobs(db, scan.id)
    db.refresh(scan)
    return _scan_out(scan)


@router.post("/sources/{source_id}/upload", response_model=list[EventOut])
async def upload(
    source_id: int,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> list[EventOut]:
    """Manual check: upload a saved copy of the official page or PDF."""
    source = db.get(MonitoredSource, source_id)
    if source is None:
        raise HTTPException(404, "source_not_found")
    data = await file.read()
    try:
        scan, found = upload_copy(db, source, data, file.filename, user.id)
    except IngestError as exc:
        raise HTTPException(422, {"code": "bad_file", "message": str(exc)}) from exc
    notify_admins(db, scan)
    record(
        db,
        "monitoring.upload",
        actor_user_id=user.id,
        target=source.key,
        details={"events": [e.kind for e in found]},
        request=request,
    )
    db.commit()
    _queue_jobs(db, scan.id)
    return [_event_out(e) for e in found]


@router.post("/events/{event_id}/resolve", response_model=EventOut)
def resolve(
    event_id: int,
    body: ResolveIn,
    request: Request,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
) -> EventOut:
    event = db.get(SourceEvent, event_id)
    if event is None:
        raise HTTPException(404, "event_not_found")
    if event.resolved_at is not None:
        raise HTTPException(409, "already_resolved")
    resolve_event(db, event, user.id, body.resolution)
    record(
        db,
        "monitoring.resolve",
        actor_user_id=user.id,
        target=str(event.id),
        details={"resolution": body.resolution},
        request=request,
    )
    db.commit()
    return _event_out(event)


@router.get("/coverage")
def coverage(_: User = Depends(staff)) -> dict[str, Any]:
    """The scheme inventory (official sources checked and what was found)."""
    data: dict[str, Any] = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))
    return data
