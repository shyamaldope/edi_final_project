"""Run the scheduled jobs once, now (local mode has no Celery beat running).

    python scripts/run_jobs.py          # from backend/ with PYTHONPATH=.
    .\\scripts\\local.ps1 jobs

The same task functions the scheduler calls (backend/app/jobs/tasks.py):
purge raw uploads past their TTL, daily student emails, purge expired operator
sessions, and re-fetch URL-sourced GRs to detect changes.
"""

from app.jobs.tasks import (
    check_gr_changes,
    daily_notifications,
    purge_documents,
    purge_operator_sessions,
)


def main() -> None:
    print(f"Raw uploads deleted (past TTL): {purge_documents()}")
    print(f"Emails sent: {daily_notifications()}")
    print(f"Operator sessions ended: {purge_operator_sessions()}")
    print(f"Changed GRs (new review jobs): {check_gr_changes()}")


if __name__ == "__main__":
    main()
