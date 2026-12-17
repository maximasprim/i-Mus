"""vendor payouts

Revision ID: 0028
Revises: 0027
"""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("vendor_payouts"):
        op.create_table(
            "vendor_payouts",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("vendor_id", sa.Uuid, nullable=False, index=True),
            sa.Column("period_start", sa.Date, nullable=False),
            sa.Column("period_end", sa.Date, nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="KES"),
            sa.Column("units", sa.Integer, nullable=False),
            sa.Column("gross_minor", sa.Integer, nullable=False),
            sa.Column("refund_minor", sa.Integer, nullable=False),
            sa.Column("commission_bps", sa.Integer, nullable=False),
            sa.Column("commission_minor", sa.Integer, nullable=False),
            sa.Column("net_minor", sa.Integer, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
            sa.Column("reference", sa.String(40)),
            sa.Column("created_by_user_id", sa.Uuid),
            sa.Column("paid_by_user_id", sa.Uuid),
            sa.Column("paid_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], name="fk_vendor_payouts_vendor"),
            sa.CheckConstraint("status in ('pending','paid','cancelled')", name="ck_vendor_payouts_status"),
            sa.CheckConstraint("net_minor > 0", name="ck_vendor_payouts_positive"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE vendor_payouts ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE vendor_payouts FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON vendor_payouts")
        op.execute(
            "CREATE POLICY tenant_isolation ON vendor_payouts "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("vendor_payouts")
