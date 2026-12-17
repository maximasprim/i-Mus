"""customers (per-shop shopper records) linked from orders

Revision ID: 0012
Revises: 0011
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
        sa.Column("email", sa.String(320)),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("tags", sa.JSON, nullable=False),
        sa.Column("marketing_opt_in", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_customers_tenant_phone"),
    )
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("customer_id", sa.Uuid, nullable=True))
        batch.create_index("ix_orders_customer_id", ["customer_id"])
        batch.create_foreign_key("fk_orders_customer", "customers", ["tenant_id", "customer_id"], ["tenant_id", "id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE customers ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE customers FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON customers "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )
        # The backfill below reads and writes every shop's rows. FORCE would apply the policy to the table owner
        # too and the backfill would silently see no orders, so it is lifted for the backfill and restored after.
        op.execute("ALTER TABLE customers NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE orders NO FORCE ROW LEVEL SECURITY")

    # Existing orders become customers: one per (shop, phone), keeping the most recent name and email.
    orders = sa.table(
        "orders", sa.column("id", sa.Uuid), sa.column("tenant_id", sa.Uuid), sa.column("customer_phone", sa.String),
        sa.column("customer_name", sa.String), sa.column("customer_email", sa.String), sa.column("created_at", sa.DateTime),
        sa.column("customer_id", sa.Uuid),
    )
    customers = sa.table(
        "customers", sa.column("id", sa.Uuid), sa.column("tenant_id", sa.Uuid), sa.column("phone", sa.String), sa.column("name", sa.String),
        sa.column("email", sa.String), sa.column("tags", sa.JSON),
    )
    rows = bind.execute(
        sa.select(orders.c.id, orders.c.tenant_id, orders.c.customer_phone, orders.c.customer_name, orders.c.customer_email).order_by(orders.c.created_at)
    ).all()
    made: dict[tuple, uuid.UUID] = {}
    for oid, tid, phone, name, email in rows:
        key = (tid, phone)
        if key not in made:
            made[key] = uuid.uuid4()
            bind.execute(customers.insert().values(id=made[key], tenant_id=tid, phone=phone, name=name or "", email=email, tags=[]))
        else:  # later orders carry the newer details
            bind.execute(customers.update().where(customers.c.id == made[key]).values(name=name or "", email=email))
        bind.execute(orders.update().where(orders.c.id == oid).values(customer_id=made[key]))

    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE customers FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE orders FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("fk_orders_customer", type_="foreignkey")
        batch.drop_index("ix_orders_customer_id")
        batch.drop_column("customer_id")
    op.drop_table("customers")
