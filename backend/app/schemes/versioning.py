"""Scheme versions: create, publish (with guards), roll back, list published.

Users only ever see `published` versions (SPEC §4).
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Scheme, SchemeVersion
from app.rules.dsl import SchemeDSL
from app.rules.todo_check import find_todos


class PublishError(Exception):
    pass


def get_or_create_scheme(db: Session, scheme_id: str) -> Scheme:
    scheme = db.scalar(select(Scheme).where(Scheme.scheme_id == scheme_id))
    if scheme is None:
        scheme = Scheme(scheme_id=scheme_id)
        db.add(scheme)
        db.flush()
    return scheme


def create_version(
    db: Session,
    dsl: SchemeDSL,
    status: str = "needs_review",
    created_by_id: int | None = None,
    notes: str | None = None,
) -> SchemeVersion:
    """Store `dsl` as the next version number of its scheme."""
    scheme = get_or_create_scheme(db, dsl.scheme_id)
    latest = db.scalar(
        select(func.max(SchemeVersion.version)).where(SchemeVersion.scheme_pk == scheme.id)
    )
    number = (latest or 0) + 1
    stored = dsl.model_copy(update={"version": number, "status": status})
    row = SchemeVersion(
        scheme_pk=scheme.id,
        version=number,
        status=status,
        dsl=stored.model_dump(mode="json", by_alias=True),
        notes=notes,
        created_by_id=created_by_id,
    )
    db.add(row)
    db.flush()
    return row


def to_dsl(row: SchemeVersion) -> SchemeDSL:
    return SchemeDSL.model_validate(row.dsl)


def publish(
    db: Session, row: SchemeVersion, reviewer_id: int | None, reviewer_name: str
) -> SchemeVersion:
    """Make `row` the live version. Refuses if any official value is still TODO."""
    dsl = to_dsl(row)
    todos = find_todos(dsl)
    if todos:
        raise PublishError(f"{dsl.scheme_id} has unverified values: {', '.join(todos)}")
    if not dsl.synthetic and dsl.verification.status != "verified":
        # A real scheme reaches students only when its rules trace to an official source.
        raise PublishError(
            f"{dsl.scheme_id} is not verified from an official source "
            f"(verification.status = {dsl.verification.status})"
        )
    for other in db.scalars(
        select(SchemeVersion).where(
            SchemeVersion.scheme_pk == row.scheme_pk,
            SchemeVersion.status == "published",
            SchemeVersion.id != row.id,
        )
    ):
        other.status = "archived"
        other.dsl = {**other.dsl, "status": "archived"}
    now = datetime.now(UTC)
    row.status = "published"
    row.reviewed_by_id = reviewer_id
    row.published_at = now
    row.dsl = {
        **row.dsl,
        "status": "published",
        "reviewed_by": reviewer_name,
        "reviewed_at": now.isoformat(timespec="seconds"),
    }
    db.flush()
    return row


def rollback(
    db: Session, scheme_id: str, to_version: int, reviewer_id: int | None, reviewer_name: str
) -> SchemeVersion:
    """Re-publish an older version as a NEW version (history is never rewritten)."""
    scheme = db.scalar(select(Scheme).where(Scheme.scheme_id == scheme_id))
    if scheme is None:
        raise PublishError(f"unknown scheme {scheme_id}")
    old = db.scalar(
        select(SchemeVersion).where(
            SchemeVersion.scheme_pk == scheme.id, SchemeVersion.version == to_version
        )
    )
    if old is None:
        raise PublishError(f"{scheme_id} has no version {to_version}")
    copy = create_version(db, to_dsl(old), status="approved", notes=f"rollback to v{to_version}")
    return publish(db, copy, reviewer_id, reviewer_name)


def published_versions(db: Session, include_synthetic: bool | None = None) -> list[SchemeVersion]:
    """Live scheme versions. Synthetic (made-up) schemes are left out unless the
    INCLUDE_SYNTHETIC_SCHEMES setting (tests, old demo) or the caller asks for them."""
    if include_synthetic is None:
        include_synthetic = get_settings().include_synthetic_schemes
    rows = db.scalars(
        select(SchemeVersion)
        .where(SchemeVersion.status == "published")
        .order_by(SchemeVersion.scheme_pk)
    )
    return [r for r in rows if include_synthetic or not r.dsl.get("synthetic", False)]


def published_schemes(db: Session) -> list[SchemeDSL]:
    return [to_dsl(row) for row in published_versions(db)]


def latest_version(db: Session, scheme_id: str) -> SchemeVersion | None:
    scheme = db.scalar(select(Scheme).where(Scheme.scheme_id == scheme_id))
    if scheme is None:
        return None
    return db.scalar(
        select(SchemeVersion)
        .where(SchemeVersion.scheme_pk == scheme.id)
        .order_by(SchemeVersion.version.desc())
        .limit(1)
    )
