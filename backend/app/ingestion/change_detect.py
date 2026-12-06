"""GR change detection (SPEC F15): re-fetch, compare the hash, re-extract.

For every GR that came from a URL, fetch it again (same allow-list, robots.txt and
MahaDBT/myScheme/DigiLocker block as the URL connector). If the bytes changed
(different SHA-256), store it as a NEW source with the same doc_id and run the normal
ingestion pipeline. That pipeline creates a review task whose diff compares the new
rules with the live version, so a reviewer sees exactly what changed before anything
is published. Unchanged GRs cost nothing (no LLM call).

Runs daily from the scheduler (Celery beat, or `scripts/run_jobs.py` in local mode)
and on demand from the admin API.
"""

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion import connectors
from app.ingestion.connectors import Fetcher, IngestError, http_fetch
from app.ingestion.pipeline import create_job, create_source
from app.models import Source


class ChangeResult(BaseModel):
    doc_id: str
    url: str
    status: str  # unchanged | changed | error
    detail: str | None = None
    job_id: int | None = None


def latest_url_sources(db: Session) -> list[Source]:
    """The newest source row per doc_id, for GRs that have a URL."""
    rows = db.scalars(
        select(Source).where(Source.url.is_not(None)).order_by(Source.id.desc())
    ).all()
    seen: set[str] = set()
    latest = []
    for row in rows:
        if row.doc_id not in seen:
            seen.add(row.doc_id)
            latest.append(row)
    return latest


def check_for_changes(
    db: Session, fetch: Fetcher = http_fetch, user_id: int | None = None
) -> tuple[list[ChangeResult], list[int]]:
    """Return one result per URL source, and the ingestion job ids to run."""
    results, jobs = [], []
    for old in latest_url_sources(db):
        url = old.url or ""
        try:
            raw = connectors.from_url(url, fetch)
        except IngestError as exc:
            results.append(
                ChangeResult(doc_id=old.doc_id, url=url, status="error", detail=str(exc))
            )
            continue
        if raw.sha256 == old.sha256:
            results.append(ChangeResult(doc_id=old.doc_id, url=url, status="unchanged"))
            continue
        new = create_source(
            db,
            raw,
            origin="url",
            doc_id=old.doc_id,
            scheme_id=old.scheme_id,
            title=old.title,
            synthetic=old.synthetic,
            user_id=user_id,
        )
        job = create_job(db, new, user_id)
        jobs.append(job.id)
        results.append(ChangeResult(doc_id=old.doc_id, url=url, status="changed", job_id=job.id))
    db.flush()
    return results, jobs
