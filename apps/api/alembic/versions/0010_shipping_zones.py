"""shipping zones

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "shipping_zones",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("counties", sa.JSON, nullable=False),
        sa.Column("fee_minor", sa.Integer, nullable=False),
        sa.Column("free_over_minor", sa.Integer),
        sa.Column("min_days", sa.Integer, nullable=False, server_default="1"),
        sa.Column("max_days", sa.Integer, nullable=False, server_default="3"),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_shipping_zones_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_shipping_zones_tenant_name"),
        sa.CheckConstraint("fee_minor >= 0", name="ck_shipping_fee_nonneg"),
        sa.CheckConstraint("free_over_minor IS NULL OR free_over_minor > 0", name="ck_shipping_free_over"),
        sa.CheckConstraint("min_days >= 0 AND max_days >= min_days", name="ck_shipping_days"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE shipping_zones ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE shipping_zones FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON shipping_zones "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("shipping_zones")
