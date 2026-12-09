"""Notification recipient and failure reason columns.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("recipient", sa.String(length=320), nullable=True))
    op.add_column("notifications", sa.Column("error", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("notifications", "error")
    op.drop_column("notifications", "recipient")
