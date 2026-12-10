"""Admin: automation jobs and platform analytics (SPEC F15 change detection, F16, F17).

POST /api/admin/sources/check-changes   re-fetch URL GRs; changed ones are re-ingested
                                        (review task with a diff vs the live rules)
POST /api/admin/jobs/run                run the daily jobs now (demo / local mode)
GET  /api/admin/analytics               aggregated issues + schemes + ingestion jobs
"""

from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.ingestion.change_detect import ChangeResult, check_for_changes
from app.institutions.dashboard import Analytics, all_student_rows, analytics
from app.jobs.tasks import ingest_gr
from app.models import (
    IngestionJob,
    Institution,
    InstitutionMember,
    ReviewTask,
    Role,
    SchemeVersion,
    User,
)
from app.notifications.service import run_student_jobs
from app.operator.service import purge_expired_sessions

router = APIRouter(prefix="/api/admin", tags=["admin-jobs"])
# Scheme review is part of the Admin workspace (the separate reviewer login is retired).
staff = require_roles(Role.SUPER_ADMIN)
super_admin = require_roles(Role.SUPER_ADMIN)


@router.post("/sources/check-changes", response_model=list[ChangeResult])
def check_changes(
    request: Request, user: User = Depends(staff), db: Session = Depends(get_db)
) -> list[ChangeResult]:
    results, jobs = check_for_changes(db, user_id=user.id)
    record(db, "sources.check_changes", actor_user_id=user.id,
           details={"changed": len(jobs), "checked": len(results)}, request=request)  # fmt: skip
    db.commit()
    for job_id in jobs:
        ingest_gr.delay(job_id)  # local mode: runs now
    return results


class JobsResult(BaseModel):
    notifications: dict[str, int]
    operator_sessions_purged: int


@router.post("/jobs/run", response_model=JobsResult)
def run_jobs(
    request: Request, user: User = Depends(super_admin), db: Session = Depends(get_db)
) -> JobsResult:
    sent = run_student_jobs(db, date.today())
    purged = purge_expired_sessions(db)
    record(db, "jobs.run", actor_user_id=user.id, details={**sent, "purged": purged},
           request=request)  # fmt: skip
    db.commit()
    return JobsResult(notifications=sent, operator_sessions_purged=purged)


class PlatformAnalytics(BaseModel):
    issues: Analytics
    schemes: dict[str, int]  # scheme version status -> count
    ingestion_jobs: dict[str, int]  # job status -> count
    real_published: int = 0
    synthetic_published: int = 0
    open_review_tasks: int = 0
    real_students: int = 0
    synthetic_students: int = 0


@router.get("/analytics", response_model=PlatformAnalytics)
def platform_analytics(
    _: User = Depends(super_admin), db: Session = Depends(get_db)
) -> PlatformAnalytics:
    versions = Counter(db.scalars(select(SchemeVersion.status)))
    published_rows = list(
        db.scalars(select(SchemeVersion).where(SchemeVersion.status == "published"))
    )
    syn_pub = sum(1 for r in published_rows if r.dsl.get("synthetic", False))
    real_pub = len(published_rows) - syn_pub
    open_tasks = len(list(db.scalars(select(ReviewTask.id).where(ReviewTask.status == "open"))))
    jobs = Counter(db.scalars(select(IngestionJob.status)))
    all_rows = all_student_rows(db)
    syn_inst_ids = set(
        db.scalars(select(Institution.id).where(Institution.synthetic.is_(True))).all()
    )
    syn_user_ids = (
        set(
            db.scalars(
                select(InstitutionMember.user_id).where(
                    InstitutionMember.institution_id.in_(syn_inst_ids)
                )
            ).all()
        )
        if syn_inst_ids
        else set()
    )
    syn_students = sum(1 for r in all_rows if r.user_id in syn_user_ids)
    real_students = max(0, len(all_rows) - syn_students)
    return PlatformAnalytics(
        issues=analytics(all_rows),
        schemes=dict(versions),
        ingestion_jobs=dict(jobs),
        real_published=real_pub,
        synthetic_published=syn_pub,
        open_review_tasks=open_tasks,
        real_students=real_students,
        synthetic_students=syn_students,
    )
