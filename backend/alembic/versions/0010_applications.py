"""Application preparation and tracking: application_records.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "application_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("scheme_id", sa.String(80), nullable=False),
        sa.Column("scheme_version", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False, server_default="preparing"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_snapshot", sa.JSON(), nullable=True),
        sa.Column("handed_off_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("official_reference", sa.String(60), nullable=True),
        sa.Column(
            "government_status", sa.String(30), nullable=False, server_default="not_reported"
        ),
        sa.Column("government_status_note", sa.Text(), nullable=True),
        sa.Column("government_status_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "scheme_id"),
    )


def downgrade() -> None:
    op.drop_table("application_records")
