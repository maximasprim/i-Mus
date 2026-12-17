"""marketplace vendors, products.vendor_id

Revision ID: 0022
Revises: 0021

On a fresh install, migration 0001 builds `products` from the current model, so the vendor_id column may already exist;
it is only added when missing. The composite foreign key is added here (Postgres only) because vendors did not exist
when 0001 ran.
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("contact_email", sa.String(254), nullable=False),
        sa.Column("contact_phone", sa.String(20)),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="applied"),
        sa.Column("commission_bps", sa.Integer, nullable=False, server_default="1000"),
        sa.Column("decision_note", sa.String(300), nullable=False, server_default=""),
        sa.Column("decided_by_user_id", sa.Uuid),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vendors_tenant_id"),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_vendors_tenant_slug"),
        sa.CheckConstraint("status in ('applied','approved','rejected','suspended')", name="ck_vendors_status"),
        sa.CheckConstraint("commission_bps >= 0 and commission_bps <= 5000", name="ck_vendors_commission"),
    )
    columns = {c["name"] for c in sa.inspect(bind).get_columns("products")}
    if "vendor_id" not in columns:
        op.add_column("products", sa.Column("vendor_id", sa.Uuid, nullable=True))
    if bind.dialect.name == "postgresql":
        op.create_foreign_key("fk_products_vendor", "products", "vendors", ["tenant_id", "vendor_id"], ["tenant_id", "id"])
        op.execute("ALTER TABLE vendors ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE vendors FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON vendors "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("fk_products_vendor", "products", type_="foreignkey")
    op.drop_table("vendors")
    # products.vendor_id stays: migration 0001's downgrade drops the whole table, and dropping a column on SQLite is not portable.
