"""Gemini document reading: documents.extract_info (which reader ran, and why it fell back).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable, no default: existing documents are untouched.
    op.add_column("documents", sa.Column("extract_info", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "extract_info")
