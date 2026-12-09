"""Run the scheduled jobs once, now (local mode has no Celery beat running).

    python scripts/run_jobs.py          # from backend/ with PYTHONPATH=.
    .\\scripts\\local.ps1 jobs

The same task functions the scheduler calls (backend/app/jobs/tasks.py):
purge raw uploads past their TTL, daily student emails, purge expired operator
sessions, re-fetch URL-sourced GRs to detect changes, and scan the official
scheme sources (new schemes, changed pages, overdue manual checks).
"""

from app.jobs.tasks import (
    check_gr_changes,
    daily_notifications,
    monitor_sources,
    purge_documents,
    purge_operator_sessions,
)


def main() -> None:
    print(f"Raw uploads deleted (past TTL): {purge_documents()}")
    print(f"Emails sent: {daily_notifications()}")
    print(f"Operator sessions ended: {purge_operator_sessions()}")
    print(f"Changed GRs (new review jobs): {check_gr_changes()}")
    print(f"Official-source scan: {monitor_sources()}")


if __name__ == "__main__":
    main()
