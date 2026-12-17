"""disputes

Revision ID: 0030
Revises: 0029
"""
import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("disputes"):
        op.create_table(
            "disputes",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("order_id", sa.Uuid, nullable=False, index=True),
            sa.Column("product_id", sa.Uuid),
            sa.Column("vendor_id", sa.Uuid, index=True),
            sa.Column("reason", sa.String(20), nullable=False),
            sa.Column("message", sa.Text, nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("seller_reply", sa.Text),
            sa.Column("replied_at", sa.DateTime(timezone=True)),
            sa.Column("resolution_note", sa.Text),
            sa.Column("resolved_by_user_id", sa.Uuid),
            sa.Column("resolved_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_disputes_order"),
            sa.CheckConstraint("status in ('open','seller_replied','resolved_refund','resolved_no_action')", name="ck_disputes_status"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE disputes ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE disputes FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON disputes")
        op.execute(
            "CREATE POLICY tenant_isolation ON disputes "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("disputes")
