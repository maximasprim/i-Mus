"""product variants: size/colour options with their own price and stock

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_VARIANT_FK = (["tenant_id", "product_id", "variant_id"], ["tenant_id", "product_id", "id"])


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "product_variants",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("product_id", sa.Uuid, nullable=False, index=True),
        sa.Column("options", sa.JSON, nullable=False),
        sa.Column("combo_key", sa.String(300), nullable=False),
        sa.Column("sku", sa.String(80)),
        sa.Column("price_minor", sa.Integer),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_variants_tenant_id"),
        sa.UniqueConstraint("tenant_id", "product_id", "id", name="uq_variants_tenant_product_id"),
        sa.UniqueConstraint("tenant_id", "combo_key", "product_id", name="uq_variants_combo"),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], name="fk_variants_product"),
        sa.CheckConstraint("price_minor IS NULL OR price_minor >= 0", name="ck_variants_price_nonneg"),
    )

    for table, fk_name in (
        ("inventory_balances", "fk_balance_variant"), ("stock_movements", "fk_movement_variant"),
        ("order_items", "fk_order_items_variant"), ("stock_reservations", "fk_reservation_variant"),
    ):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("variant_id", sa.Uuid, nullable=True))
            batch.create_foreign_key(fk_name, "product_variants", *_VARIANT_FK)
    with op.batch_alter_table("order_items") as batch:
        batch.add_column(sa.Column("variant_label", sa.String(200), nullable=True))

    # Plain products keep one balance row per warehouse; variants get one per variant and warehouse.
    with op.batch_alter_table("inventory_balances") as batch:
        batch.drop_constraint("uq_balance_product_warehouse", type_="unique")
    op.create_index(
        "uq_balance_product_warehouse", "inventory_balances", ["tenant_id", "product_id", "warehouse_id"], unique=True,
        sqlite_where=sa.text("variant_id IS NULL"), postgresql_where=sa.text("variant_id IS NULL"),
    )
    op.create_index(
        "uq_balance_variant_warehouse", "inventory_balances", ["tenant_id", "variant_id", "warehouse_id"], unique=True,
        sqlite_where=sa.text("variant_id IS NOT NULL"), postgresql_where=sa.text("variant_id IS NOT NULL"),
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE product_variants ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE product_variants FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON product_variants "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_index("uq_balance_variant_warehouse", table_name="inventory_balances")
    op.drop_index("uq_balance_product_warehouse", table_name="inventory_balances")
    with op.batch_alter_table("inventory_balances") as batch:
        batch.create_unique_constraint("uq_balance_product_warehouse", ["tenant_id", "product_id", "warehouse_id"])
    with op.batch_alter_table("order_items") as batch:
        batch.drop_column("variant_label")
    for table, fk_name in (
        ("inventory_balances", "fk_balance_variant"), ("stock_movements", "fk_movement_variant"),
        ("order_items", "fk_order_items_variant"), ("stock_reservations", "fk_reservation_variant"),
    ):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(fk_name, type_="foreignkey")
            batch.drop_column("variant_id")
    op.drop_table("product_variants")
