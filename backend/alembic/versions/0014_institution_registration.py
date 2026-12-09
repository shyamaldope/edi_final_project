"""Institution public registration status and contact/registration details.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "institutions",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="approved"),
    )
    op.add_column("institutions", sa.Column("address", sa.String(length=300), nullable=True))
    op.add_column("institutions", sa.Column("contact_email", sa.String(length=255), nullable=True))
    op.add_column("institutions", sa.Column("contact_phone", sa.String(length=30), nullable=True))
    op.add_column(
        "institutions", sa.Column("registration_number", sa.String(length=100), nullable=True)
    )
    op.add_column("institutions", sa.Column("review_note", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("institutions", "review_note")
    op.drop_column("institutions", "registration_number")
    op.drop_column("institutions", "contact_phone")
    op.drop_column("institutions", "contact_email")
    op.drop_column("institutions", "address")
    op.drop_column("institutions", "status")
