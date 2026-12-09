"""Institute invitation lifecycle, delivery tracking, expiry, and email verification.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("institution_invites") as batch_op:
        batch_op.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "delivery_status", sa.String(length=20), nullable=False, server_default="pending"
            )
        )
        batch_op.add_column(sa.Column("delivery_error", sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column("accepted_by_user_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_institution_invites_accepted_by_user_id",
            "users",
            ["accepted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.add_column(
            sa.Column("verification_code_hash", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("verification_expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index("ix_institution_invites_email", ["email"])


def downgrade() -> None:
    with op.batch_alter_table("institution_invites") as batch_op:
        batch_op.drop_index("ix_institution_invites_email")
        batch_op.drop_constraint(
            "fk_institution_invites_accepted_by_user_id", type_="foreignkey"
        )
        batch_op.drop_column("verification_expires_at")
        batch_op.drop_column("verification_code_hash")
        batch_op.drop_column("accepted_by_user_id")
        batch_op.drop_column("delivery_error")
        batch_op.drop_column("delivery_status")
        batch_op.drop_column("sent_at")
        batch_op.drop_column("revoked_at")
        batch_op.drop_column("expires_at")
