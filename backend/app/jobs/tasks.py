"""Background tasks. In local mode (no REDIS_URL) they run in-process."""

from app.core.db import get_sessionmaker
from app.ingestion.pipeline import run_ingestion
from app.jobs.celery_app import celery_app


@celery_app.task(name="jobs.ingest_gr")  # type: ignore[misc]  # celery is untyped
def ingest_gr(job_id: int) -> str:
    """Run the ingestion pipeline for one job, in its own DB session."""
    with get_sessionmaker()() as db:
        job = run_ingestion(db, job_id)
        return job.status
