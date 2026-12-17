"""device details on refresh tokens (for the signed-in devices list)

Revision ID: 0038
Revises: 0037
"""
import sqlalchemy as sa
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("refresh_tokens")}
    if "user_agent" not in have:
        op.add_column("refresh_tokens", sa.Column("user_agent", sa.String(300)))
    if "ip" not in have:
        op.add_column("refresh_tokens", sa.Column("ip", sa.String(45)))


def downgrade() -> None:
    op.drop_column("refresh_tokens", "ip")
    op.drop_column("refresh_tokens", "user_agent")
