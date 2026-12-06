"""Background tasks. In local mode (no REDIS_URL) they run in-process."""

from app.core.db import get_sessionmaker
from app.documents.pipeline import process_document, purge_expired
from app.ingestion.pipeline import run_ingestion
from app.jobs.celery_app import celery_app


@celery_app.task(name="jobs.ingest_gr")  # type: ignore[misc]  # celery is untyped
def ingest_gr(job_id: int) -> str:
    """Run the ingestion pipeline for one job, in its own DB session."""
    with get_sessionmaker()() as db:
        job = run_ingestion(db, job_id)
        return job.status


@celery_app.task(name="jobs.process_document")  # type: ignore[misc]
def process_document_task(doc_id: int) -> str:
    """Preprocess + OCR + classify + extract one uploaded document."""
    with get_sessionmaker()() as db:
        return process_document(db, doc_id).status


@celery_app.task(name="jobs.purge_documents")  # type: ignore[misc]
def purge_documents() -> int:
    """Delete original document files older than DOC_RAW_TTL_HOURS (run hourly by beat)."""
    with get_sessionmaker()() as db:
        return purge_expired(db)
