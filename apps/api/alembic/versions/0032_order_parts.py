"""vendor order parts

Revision ID: 0032
Revises: 0031
"""
import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("order_parts"):
        op.create_table(
            "order_parts",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("order_id", sa.Uuid, nullable=False, index=True),
            sa.Column("vendor_id", sa.Uuid, nullable=False, index=True),
            sa.Column("lines", sa.JSON, nullable=False),
            sa.Column("units", sa.Integer, nullable=False),
            sa.Column("gross_minor", sa.Integer, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="new"),
            sa.Column("note", sa.String(300), nullable=False, server_default=""),
            sa.Column("status_changed_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_parts_order"),
            sa.ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], name="fk_order_parts_vendor"),
            sa.UniqueConstraint("tenant_id", "order_id", "vendor_id", name="uq_order_parts_order_vendor"),
            sa.CheckConstraint("status in ('new','accepted','rejected','packed','shipped','delivered')", name="ck_order_parts_status"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE order_parts ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE order_parts FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON order_parts")
        op.execute(
            "CREATE POLICY tenant_isolation ON order_parts "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("order_parts")
