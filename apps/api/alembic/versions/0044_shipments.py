"""Shipments (parcels) for orders

Revision ID: 0044
Revises: 0043
"""
import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("shipments"):
        op.create_table(
            "shipments",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
            sa.Column("order_id", sa.Uuid, nullable=False, index=True),
            sa.Column("carrier", sa.String(60), nullable=False),
            sa.Column("tracking_number", sa.String(60)),
            sa.Column("tracking_url", sa.String(500)),
            sa.Column("note", sa.String(300)),
            sa.Column("status", sa.String(10), nullable=False, server_default="shipped"),
            sa.Column("created_by", sa.Uuid),
            sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("delivered_at", sa.DateTime(timezone=True)),
            sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], ondelete="CASCADE", name="fk_shipments_order"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE shipments ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE shipments FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON shipments")
        op.execute(
            "CREATE POLICY tenant_isolation ON shipments "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("shipments")
