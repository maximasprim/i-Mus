"""suppliers and purchase orders

Revision ID: 0015
Revises: 0014
"""
import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_STATES = ("draft", "ordered", "partially_received", "received", "cancelled", "closed")
_POLICY = (
    "CREATE POLICY tenant_isolation ON {t} "
    "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(30)),
        sa.Column("email", sa.String(320)),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_suppliers_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_suppliers_tenant_name"),
    )
    op.create_table(
        "purchase_order_counters",
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("last_number", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("supplier_id", sa.Uuid, nullable=False, index=True),
        sa.Column("warehouse_id", sa.Uuid, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft", index=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total_cost_minor", sa.Integer, nullable=False, server_default="0"),
        sa.Column("expected_date", sa.Date),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("ordered_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pos_tenant_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_pos_tenant_number"),
        sa.ForeignKeyConstraint(["tenant_id", "supplier_id"], ["suppliers.tenant_id", "suppliers.id"], name="fk_po_supplier"),
        sa.ForeignKeyConstraint(["tenant_id", "warehouse_id"], ["warehouses.tenant_id", "warehouses.id"], name="fk_po_warehouse"),
        sa.CheckConstraint("status in (" + ",".join(f"'{s}'" for s in _STATES) + ")", name="ck_po_status"),
        sa.CheckConstraint("total_cost_minor >= 0", name="ck_po_total_nonneg"),
    )
    op.create_table(
        "purchase_order_lines",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("purchase_order_id", sa.Uuid, nullable=False, index=True),
        sa.Column("product_id", sa.Uuid, nullable=False),
        sa.Column("variant_id", sa.Uuid),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("variant_label", sa.String(200)),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("received", sa.Integer, nullable=False, server_default="0"),
        sa.Column("unit_cost_minor", sa.Integer, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_po_lines_tenant_id"),
        sa.ForeignKeyConstraint(["tenant_id", "purchase_order_id"], ["purchase_orders.tenant_id", "purchase_orders.id"], name="fk_po_line_po"),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_po_line_product"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.product_id", "product_variants.id"], name="fk_po_line_variant",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_po_line_qty"),
        sa.CheckConstraint("unit_cost_minor >= 0", name="ck_po_line_cost"),
        sa.CheckConstraint("received >= 0 AND received <= quantity", name="ck_po_line_received"),
    )
    if op.get_bind().dialect.name == "postgresql":
        for t in ("suppliers", "purchase_order_counters", "purchase_orders", "purchase_order_lines"):
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(_POLICY.format(t=t))


def downgrade() -> None:
    for t in ("purchase_order_lines", "purchase_orders", "purchase_order_counters", "suppliers"):
        op.drop_table(t)
