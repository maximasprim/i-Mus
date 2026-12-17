"""inventory and orders

Revision ID: 0004
Revises: 0003

Explicit DDL. The guard on products.track_inventory exists because baseline 0001 is built from the
models and so already has the column on a fresh database; it goes away when 0001 is rewritten.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "warehouses", "inventory_balances", "stock_movements", "order_counters", "orders", "order_items",
    "order_events", "stock_reservations",
)
now = sa.func.now()


def _ts(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=now)


def upgrade() -> None:
    bind = op.get_bind()
    if "track_inventory" not in {c["name"] for c in sa.inspect(bind).get_columns("products")}:
        op.add_column("products", sa.Column("track_inventory", sa.Boolean, nullable=False, server_default=sa.false()))

    op.create_table(
        "warehouses",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("is_default", sa.Boolean, nullable=False, server_default=sa.false()),
        _ts("created_at"), _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_warehouses_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_warehouses_tenant_name"),
    )
    op.create_table(
        "inventory_balances",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("product_id", sa.Uuid, nullable=False),
        sa.Column("warehouse_id", sa.Uuid, nullable=False),
        sa.Column("on_hand", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reserved", sa.Integer, nullable=False, server_default="0"),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "product_id", "warehouse_id", name="uq_balance_product_warehouse"),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_balance_product"),
        sa.ForeignKeyConstraint(["tenant_id", "warehouse_id"], ["warehouses.tenant_id", "warehouses.id"], name="fk_balance_warehouse"),
        sa.CheckConstraint("on_hand >= 0", name="ck_balance_on_hand_nonneg"),
        sa.CheckConstraint("reserved >= 0", name="ck_balance_reserved_nonneg"),
        sa.CheckConstraint("reserved <= on_hand", name="ck_balance_no_oversell"),
    )
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("product_id", sa.Uuid, nullable=False, index=True),
        sa.Column("warehouse_id", sa.Uuid, nullable=False),
        sa.Column("delta", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(200)),
        sa.Column("order_id", sa.Uuid),
        sa.Column("actor_user_id", sa.Uuid),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_movement_product"),
        sa.ForeignKeyConstraint(["tenant_id", "warehouse_id"], ["warehouses.tenant_id", "warehouses.id"], name="fk_movement_warehouse"),
    )
    op.create_table(
        "order_counters",
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("last_number", sa.Integer, nullable=False, server_default="0"),
    )
    states = ",".join(f"'{s}'" for s in (
        "pending_payment", "payment_processing", "paid", "confirmed", "processing", "ready_for_dispatch", "dispatched",
        "delivered", "cancelled", "return_requested", "returned", "refund_pending", "partially_refunded", "refunded",
    ))
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("status", sa.String(30), nullable=False, index=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("subtotal_minor", sa.Integer, nullable=False),
        sa.Column("tax_minor", sa.Integer, nullable=False),
        sa.Column("delivery_fee_minor", sa.Integer, nullable=False),
        sa.Column("total_minor", sa.Integer, nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("customer_phone", sa.String(20), nullable=False, index=True),
        sa.Column("customer_email", sa.String(320)),
        sa.Column("delivery", sa.JSON, nullable=False),
        sa.Column("tracking_token_hash", sa.String(64), nullable=False),
        _ts("created_at"), _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_orders_tenant_number"),
        sa.CheckConstraint(f"status in ({states})", name="ck_orders_status"),
        sa.CheckConstraint("subtotal_minor >= 0 AND tax_minor >= 0 AND delivery_fee_minor >= 0 AND total_minor >= 0", name="ck_orders_money_nonneg"),
    )
    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_id", sa.Uuid, nullable=False, index=True),
        sa.Column("product_id", sa.Uuid, nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("sku", sa.String(80)),
        sa.Column("unit_price_minor", sa.Integer, nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("line_total_minor", sa.Integer, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_order_items_tenant_id"),
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_items_order"),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_order_items_product"),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_qty"),
    )
    op.create_table(
        "order_events",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_id", sa.Uuid, nullable=False, index=True),
        sa.Column("from_status", sa.String(30)),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("actor_user_id", sa.Uuid),
        sa.Column("note", sa.String(200)),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_order_events_order"),
    )
    op.create_table(
        "stock_reservations",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_item_id", sa.Uuid, nullable=False),
        sa.Column("product_id", sa.Uuid, nullable=False),
        sa.Column("warehouse_id", sa.Uuid, nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="reserved"),
        sa.ForeignKeyConstraint(["tenant_id", "order_item_id"], ["order_items.tenant_id", "order_items.id"], name="fk_reservation_item"),
        sa.ForeignKeyConstraint(["tenant_id", "warehouse_id"], ["warehouses.tenant_id", "warehouses.id"], name="fk_reservation_warehouse"),
        sa.CheckConstraint("quantity > 0", name="ck_reservation_qty"),
        sa.CheckConstraint("status in ('reserved','released','consumed')", name="ck_reservation_status"),
    )

    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {table} "
                f"USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
                f"WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
            )


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        op.drop_table(table)
    op.drop_column("products", "track_inventory")
