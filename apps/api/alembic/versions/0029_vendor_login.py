"""seller login link

Revision ID: 0029
Revises: 0028
"""
import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "user_id" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("vendors")}:
        op.add_column("vendors", sa.Column("user_id", sa.Uuid, nullable=True))


def downgrade() -> None:
    pass  # see 0007
