"""Institutions, readiness snapshots, notifications, operator sessions (Phase 8).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _user_fk(name: str = "user_id", nullable: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        name,
        sa.Integer(),
        sa.ForeignKey("users.id", ondelete="SET NULL" if nullable else "CASCADE"),
        index=True,
        nullable=nullable,
    )


def _created() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def _student_info() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("course_stream", sa.String(40), nullable=True),
        sa.Column("course_year", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(20), nullable=True),
        sa.Column("district", sa.String(80), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "institutions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("district", sa.String(80), nullable=True),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        _created(),
    )
    institution_fk = sa.ForeignKey("institutions.id", ondelete="CASCADE")
    op.create_table(
        "institution_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), institution_fk, index=True, nullable=False),
        _user_fk(),
        sa.Column("member_role", sa.String(20), nullable=False),
        *_student_info(),
        _created(),
        sa.UniqueConstraint("institution_id", "user_id", name="uq_member"),
    )
    op.create_table(
        "institution_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "institution_id",
            sa.Integer(),
            sa.ForeignKey("institutions.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        *_student_info(),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        _created(),
    )
    op.create_table(
        "readiness_snapshots",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("eligible", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("with_issues", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cannot_decide", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_fk(),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("dedupe_key", sa.String(200), nullable=True, unique=True),
        _created(),
    )
    op.create_table(
        "notification_prefs",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_fk(),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.UniqueConstraint("user_id", "kind", name="uq_notification_pref"),
    )
    op.create_table(
        "operator_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user_fk("operator_id"),
        _user_fk("citizen_user_id", nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        _created(),
    )


def downgrade() -> None:
    for table in (
        "operator_sessions",
        "notification_prefs",
        "notifications",
        "readiness_snapshots",
        "institution_invites",
        "institution_members",
        "institutions",
    ):
        op.drop_table(table)
