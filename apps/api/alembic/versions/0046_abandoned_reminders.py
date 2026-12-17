"""Remember when a payment reminder was queued for an order

Revision ID: 0046
Revises: 0045
"""
import sqlalchemy as sa
from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("orders")}
    if "recovery_reminder_at" not in have:
        with op.batch_alter_table("orders") as batch:
            batch.add_column(sa.Column("recovery_reminder_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("recovery_reminder_at")
