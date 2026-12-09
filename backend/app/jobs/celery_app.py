"""Celery app for background jobs (OCR, ingestion, reminders).

Two modes, chosen by REDIS_URL:
  * Docker / production: REDIS_URL set -> real worker + beat processes.
      celery -A app.jobs.celery_app worker --loglevel=info
      celery -A app.jobs.celery_app beat --loglevel=info
  * Local mode: REDIS_URL empty -> tasks run "eagerly" (immediately, in the calling
    process). Same task code, no broker needed. Useful when Docker is unavailable.
"""

from typing import Any

from celery import Celery

from app.core.config import get_settings
from app.core.pii import install_logging

settings = get_settings()
install_logging(settings.log_level)

_local_mode = not settings.redis_url
celery_app = Celery(
    "edi",
    broker=settings.redis_url or "memory://",
    backend=settings.redis_url or "cache+memory://",
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Kolkata",
    task_always_eager=_local_mode,
    task_eager_propagates=True,
    include=["app.jobs.tasks"],
    beat_schedule={
        # SPEC §9: original uploads are deleted after DOC_RAW_TTL_HOURS.
        "purge-document-files": {"task": "jobs.purge_documents", "schedule": 3600.0},
        # SPEC F14: walk-in citizen data is deleted when the operator session expires.
        "purge-operator-sessions": {"task": "jobs.purge_operator_sessions", "schedule": 600.0},
        # SPEC F16: reminders, deadlines, scheme updates (de-duplicated, opt-in only).
        "daily-notifications": {"task": "jobs.daily_notifications", "schedule": 86400.0},
        # SPEC F15: GR change detection.
        "check-gr-changes": {"task": "jobs.check_gr_changes", "schedule": 86400.0},
        # Official-source monitoring: new schemes, changed pages, overdue manual checks.
        "monitor-sources": {"task": "jobs.monitor_sources", "schedule": 86400.0},
    },
)


@celery_app.task(name="jobs.ping")  # type: ignore[misc]  # celery is untyped
def ping() -> str:
    """Trivial task used to check that the worker is alive."""
    return "pong"


def run_task(task: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a task and return its result. In local mode this is synchronous."""
    return task.apply_async(args=args, kwargs=kwargs).get(timeout=300)
