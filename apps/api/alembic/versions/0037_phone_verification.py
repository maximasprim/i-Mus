"""phone verification columns on users

Revision ID: 0037
Revises: 0036
"""
import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

COLS = [
    sa.Column("phone", sa.String(15)),
    sa.Column("phone_verified_at", sa.DateTime(timezone=True)),
    sa.Column("phone_pending", sa.String(15)),
    sa.Column("phone_code_hash", sa.String(64)),
    sa.Column("phone_code_expires_at", sa.DateTime(timezone=True)),
    sa.Column("phone_code_attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("phone_code_sent_at", sa.DateTime(timezone=True)),
]


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    for c in COLS:
        if c.name not in have:
            op.add_column("users", c.copy())


def downgrade() -> None:
    for c in reversed(COLS):
        op.drop_column("users", c.name)
