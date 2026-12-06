"""Review queue + second extraction for the consistency check.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "scheme_version_id",
            sa.Integer(),
            sa.ForeignKey("scheme_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.Integer(),
            sa.ForeignKey("sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("validation", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("diff", sa.JSON(), nullable=False),
        sa.Column(
            "approved_version_id",
            sa.Integer(),
            sa.ForeignKey("scheme_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decisions", sa.JSON(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "decided_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_review_tasks_scheme_version_id", "review_tasks", ["scheme_version_id"])
    op.create_index("ix_review_tasks_status", "review_tasks", ["status"])
    with op.batch_alter_table("ingestion_jobs") as batch:
        batch.add_column(sa.Column("extraction_second", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ingestion_jobs") as batch:
        batch.drop_column("extraction_second")
    op.drop_table("review_tasks")
