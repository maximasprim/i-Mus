"""platform read policy on products

Revision ID: 0020
Revises: 0019

The platform dashboard and tenant list count products across all shops. With row-level security forced, those counts
were empty or partial because no shop was set. This adds a read-only policy that applies only when a platform-admin
route has set app.platform_read for the transaction. Writes still need the shop scope.
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE POLICY platform_read ON products FOR SELECT USING (current_setting('app.platform_read', true) = 'on')")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS platform_read ON products")
