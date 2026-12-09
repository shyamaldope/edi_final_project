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


@celery_app.task(name="jobs.daily_notifications")  # type: ignore[misc]
def daily_notifications() -> dict[str, int]:
    """Reminders (wrong FY / expired), deadlines and scheme updates (SPEC F16)."""
    from datetime import date  # noqa: PLC0415

    from app.notifications.service import run_student_jobs  # noqa: PLC0415

    with get_sessionmaker()() as db:
        sent = run_student_jobs(db, date.today())
        db.commit()
        return sent


@celery_app.task(name="jobs.purge_operator_sessions")  # type: ignore[misc]
def purge_operator_sessions() -> int:
    """Delete walk-in citizens' data when their operator session has expired."""
    from app.operator.service import purge_expired_sessions  # noqa: PLC0415

    with get_sessionmaker()() as db:
        count = purge_expired_sessions(db)
        db.commit()
        return count


@celery_app.task(name="jobs.check_gr_changes")  # type: ignore[misc]
def check_gr_changes() -> int:
    """Re-fetch URL GRs; changed ones are re-ingested (review task with a diff)."""
    from app.ingestion.change_detect import check_for_changes  # noqa: PLC0415

    with get_sessionmaker()() as db:
        _, jobs = check_for_changes(db)
        db.commit()
    for job_id in jobs:
        ingest_gr.delay(job_id)
    return len(jobs)


@celery_app.task(name="jobs.monitor_sources")  # type: ignore[misc]
def monitor_sources() -> dict[str, int]:
    """Scan the official scheme sources (new schemes, changed pages/GRs, overdue
    manual checks). Changed documents are re-extracted into review tasks."""
    from sqlalchemy import select  # noqa: PLC0415

    from app.models import SourceEvent  # noqa: PLC0415
    from app.monitoring.service import notify_admins, run_scan  # noqa: PLC0415

    with get_sessionmaker()() as db:
        scan = run_scan(db, trigger="scheduled")
        jobs = [
            e.ingestion_job_id
            for e in db.scalars(select(SourceEvent).where(SourceEvent.scan_id == scan.id))
            if e.ingestion_job_id
        ]
        notify_admins(db, scan)
        db.commit()
        summary = {"checked": scan.checked, "changed": scan.changed,
                   "new_items": scan.new_items, "errors": scan.errors,
                   "manual_due": scan.manual_due}  # fmt: skip
    for job_id in jobs:
        ingest_gr.delay(job_id)
    return summary


@celery_app.task(name="jobs.send_invite_batch")  # type: ignore[misc]
def send_invite_batch_task(batch_id: int) -> str:
    """Send personalized institute invitation emails for one InviteBatch."""
    from app.institutions.invites import process_invite_batch  # noqa: PLC0415

    with get_sessionmaker()() as db:
        batch = process_invite_batch(db, batch_id)
        return batch.status if batch else "not_found"
