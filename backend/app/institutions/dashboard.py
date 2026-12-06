"""The college batch dashboard (SPEC F14): readiness table, most common issues,
filters, CSV export, plus the aggregated analytics (SPEC F17).

Privacy (SPEC §9):
* a student's status is shown only if they gave the "share_institute" consent;
  otherwise the row says "not_shared" and none of their issues are counted;
* only the snapshot is read (status + issue codes), never documents or values;
* grouped analytics hide any group smaller than MIN_GROUP (10).

Speed: one query for members + users + snapshots, one for consents; the rest is
Python over a few hundred rows (AC: 200 students in < 2 s).
"""

import csv
import io
from collections import Counter
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Consent, InstitutionMember, ReadinessSnapshot, User

MIN_GROUP = 10
Status = Literal["ready", "issues", "not_started", "not_shared"]


class StudentRow(BaseModel):
    user_id: int
    name: str
    email: str
    course_stream: str | None
    course_year: int | None
    category: str | None
    district: str | None
    status: Status
    eligible: int
    issues: list[str]
    checked_at: datetime | None


class IssueCount(BaseModel):
    issue: str  # "code:document"
    students: int
    percent: float


class Dashboard(BaseModel):
    total: int
    counts: dict[str, int]  # status -> students
    top_issues: list[IssueCount]
    rows: list[StudentRow]
    filters: dict[str, list[str]]  # available values for the filter menus


class Filters(BaseModel):
    course_stream: str | None = None
    course_year: int | None = None
    category: str | None = None
    status: str | None = None


def shared_user_ids(db: Session, user_ids: list[int]) -> set[int]:
    """Students whose current "share_institute" consent is granted."""
    rows = db.scalars(
        select(Consent.user_id).where(
            Consent.user_id.in_(user_ids),
            Consent.purpose == "share_institute",
            Consent.granted.is_(True),
            Consent.revoked_at.is_(None),
        )
    )
    return set(rows)


def student_rows(db: Session, institution_id: int) -> list[StudentRow]:
    query = (
        select(InstitutionMember, User, ReadinessSnapshot)
        .join(User, User.id == InstitutionMember.user_id)
        .outerjoin(ReadinessSnapshot, ReadinessSnapshot.user_id == User.id)
        .where(
            InstitutionMember.institution_id == institution_id,
            InstitutionMember.member_role == "student",
        )
        .order_by(User.full_name)
    )
    found = db.execute(query).all()
    shared = shared_user_ids(db, [user.id for _, user, _ in found])
    rows = []
    for member, user, snap in found:
        visible = user.id in shared
        status: Status = "not_shared"
        if visible:
            status = snap.status if snap else "not_started"
        rows.append(
            StudentRow(
                user_id=user.id,
                name=user.full_name,
                email=user.email,
                course_stream=member.course_stream,
                course_year=member.course_year,
                category=member.category,
                district=member.district,
                status=status,
                eligible=snap.eligible if visible and snap else 0,
                issues=list(snap.issues) if visible and snap else [],
                checked_at=snap.computed_at if visible and snap else None,
            )
        )
    return rows


def _matches(row: StudentRow, f: Filters) -> bool:
    return (
        (f.course_stream is None or row.course_stream == f.course_stream)
        and (f.course_year is None or row.course_year == f.course_year)
        and (f.category is None or row.category == f.category)
        and (f.status is None or row.status == f.status)
    )


def build_dashboard(db: Session, institution_id: int, f: Filters) -> Dashboard:
    everyone = student_rows(db, institution_id)
    rows = [r for r in everyone if _matches(r, f)]
    counts: Counter[str] = Counter(r.status for r in rows)
    issue_counts: Counter[str] = Counter()
    for r in rows:
        issue_counts.update(set(r.issues))
    total = len(rows)
    top = [
        IssueCount(issue=issue, students=n, percent=round(100 * n / total, 1) if total else 0.0)
        for issue, n in issue_counts.most_common(8)
    ]
    options = {
        "course_stream": sorted({r.course_stream for r in everyone if r.course_stream}),
        "course_year": sorted({str(r.course_year) for r in everyone if r.course_year}),
        "category": sorted({r.category for r in everyone if r.category}),
    }
    statuses = ("ready", "issues", "not_started", "not_shared")
    return Dashboard(
        total=total,
        counts={s: counts[s] for s in statuses},
        top_issues=top,
        rows=rows,
        filters=options,
    )


def export_csv(rows: list[StudentRow]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["name", "email", "course", "year", "category", "status", "eligible_schemes", "issues"]
    )
    for r in rows:
        writer.writerow(
            [
                r.name,
                r.email,
                r.course_stream or "",
                r.course_year or "",
                r.category or "",
                r.status,
                r.eligible,
                "; ".join(r.issues),
            ]
        )
    return out.getvalue()


# ------------------------------------------------------------------ analytics (F17)


class GroupCount(BaseModel):
    group: str
    students: int
    with_issue: int | None  # None when the group is too small to show (< MIN_GROUP)


class Analytics(BaseModel):
    min_group: int = MIN_GROUP
    students: int
    by_document: list[IssueCount]
    by_district: list[GroupCount]
    by_category: list[GroupCount]


def _grouped(rows: list[StudentRow], key: str) -> list[GroupCount]:
    groups: dict[str, list[StudentRow]] = {}
    for r in rows:
        groups.setdefault(str(getattr(r, key) or "unknown"), []).append(r)
    shown, hidden = [], 0
    for name, members in sorted(groups.items()):
        if len(members) < MIN_GROUP:
            hidden += len(members)  # too small to show on its own
            continue
        with_issue = sum(bool(m.issues) for m in members)
        shown.append(GroupCount(group=name, students=len(members), with_issue=with_issue))
    if hidden:
        # All small groups become ONE line without issue counts, so no small group's
        # numbers can be read off.
        shown.append(GroupCount(group="other (small groups)", students=hidden, with_issue=None))
    return shown


def analytics(rows: list[StudentRow]) -> Analytics:
    """Aggregated issue analytics over students who share their readiness."""
    visible = [r for r in rows if r.status != "not_shared"]
    by_doc: Counter[str] = Counter()
    for r in visible:
        by_doc.update({i.split(":", 1)[1] or i for i in r.issues})
    total = len(visible)
    docs = [
        IssueCount(issue=d, students=n, percent=round(100 * n / total, 1) if total else 0.0)
        for d, n in by_doc.most_common()
        if n >= MIN_GROUP
    ]
    return Analytics(
        students=total,
        by_document=docs,
        by_district=_grouped(visible, "district"),
        by_category=_grouped(visible, "category"),
    )


def all_student_rows(db: Session) -> list[StudentRow]:
    """Every student's snapshot, for the platform-wide analytics of the super admin.
    Only ever used for AGGREGATES (min group size 10); rows are never returned."""
    query = (
        select(User, ReadinessSnapshot, InstitutionMember)
        .join(ReadinessSnapshot, ReadinessSnapshot.user_id == User.id)
        .outerjoin(InstitutionMember, InstitutionMember.user_id == User.id)
    )
    rows: dict[int, StudentRow] = {}
    for user, snap, member in db.execute(query).all():
        rows[user.id] = StudentRow(
            user_id=user.id,
            name="",
            email="",
            course_stream=member.course_stream if member else None,
            course_year=member.course_year if member else None,
            category=member.category if member else None,
            district=member.district if member else None,
            status=snap.status,
            eligible=snap.eligible,
            issues=list(snap.issues),
            checked_at=snap.computed_at,
        )
    return list(rows.values())
