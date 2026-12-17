"""shop logos

Revision ID: 0031
Revises: 0030
"""
import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("shop_logos"):
        op.create_table(
            "shop_logos",
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), primary_key=True),
            sa.Column("content_type", sa.String(30), nullable=False),
            sa.Column("data", sa.LargeBinary, nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE shop_logos ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE shop_logos FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON shop_logos")
        op.execute(
            "CREATE POLICY tenant_isolation ON shop_logos "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("shop_logos")
