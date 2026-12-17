"""Shopper accounts, saved addresses, wishlists, and the link from an order to the account that placed it

Revision ID: 0040
Revises: 0039
"""
import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

RLS = ("shopper_accounts", "shopper_addresses", "wishlist_items")


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("shopper_accounts"):
        op.create_table(
            "shopper_accounts",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("email", sa.String(320), nullable=False),
            sa.Column("password_hash", sa.String(100), nullable=False),
            sa.Column("name", sa.String(120), nullable=False, server_default=""),
            sa.Column("phone", sa.String(20)),
            sa.Column("session_version", sa.Integer, nullable=False, server_default="0"),
            sa.Column("reset_hash", sa.String(64)),
            sa.Column("reset_expires_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tenant_id", "id", name="uq_shopper_accounts_tenant_id"),
            sa.UniqueConstraint("tenant_id", "email", name="uq_shopper_accounts_tenant_email"),
        )
    if not insp.has_table("shopper_addresses"):
        op.create_table(
            "shopper_addresses",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
            sa.Column("account_id", sa.Uuid, nullable=False, index=True),
            sa.Column("label", sa.String(40), nullable=False, server_default=""),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("phone", sa.String(20), nullable=False),
            sa.Column("county", sa.String(60), nullable=False),
            sa.Column("town", sa.String(60), nullable=False, server_default=""),
            sa.Column("address_line", sa.String(200), nullable=False),
            sa.Column("instructions", sa.String(300), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "account_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_shopper_addresses_account"),
        )
    if not insp.has_table("wishlist_items"):
        op.create_table(
            "wishlist_items",
            sa.Column("tenant_id", sa.Uuid, primary_key=True),
            sa.Column("account_id", sa.Uuid, primary_key=True),
            sa.Column("product_id", sa.Uuid, primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "account_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_wishlist_account"),
            sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], ondelete="CASCADE", name="fk_wishlist_product"),
        )
    if "shopper_id" not in {c["name"] for c in insp.get_columns("orders")}:
        op.add_column("orders", sa.Column("shopper_id", sa.Uuid, nullable=True))
        op.create_index("ix_orders_shopper_id", "orders", ["shopper_id"])
    if bind.dialect.name == "postgresql":
        for t in RLS:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {t} "
                "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
                "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
            )


def downgrade() -> None:
    op.drop_index("ix_orders_shopper_id", table_name="orders")
    op.drop_column("orders", "shopper_id")
    for t in ("wishlist_items", "shopper_addresses", "shopper_accounts"):
        op.drop_table(t)
