"""multi-factor sign-in columns on users

Revision ID: 0025
Revises: 0024

Guarded: baseline 0001 builds `users` from the current model, so a fresh database may already have these columns.
"""
import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    if "totp_secret" not in have:
        op.add_column("users", sa.Column("totp_secret", sa.String(255)))
    if "totp_enabled_at" not in have:
        op.add_column("users", sa.Column("totp_enabled_at", sa.DateTime(timezone=True)))
    if "totp_last_counter" not in have:
        op.add_column("users", sa.Column("totp_last_counter", sa.Integer))
    if "recovery_hashes" not in have:
        op.add_column("users", sa.Column("recovery_hashes", sa.JSON))


def downgrade() -> None:
    pass  # see 0007: dropping columns is not portable and 0001's downgrade removes the table
