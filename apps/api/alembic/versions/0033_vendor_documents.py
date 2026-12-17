"""seller verification documents

Revision ID: 0033
Revises: 0032
"""
import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("vendor_documents"):
        op.create_table(
            "vendor_documents",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("vendor_id", sa.Uuid, nullable=False, index=True),
            sa.Column("kind", sa.String(30), nullable=False),
            sa.Column("filename", sa.String(100), nullable=False),
            sa.Column("content_type", sa.String(30), nullable=False),
            sa.Column("data", sa.LargeBinary, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
            sa.Column("review_note", sa.String(300), nullable=False, server_default=""),
            sa.Column("reviewed_by_user_id", sa.Uuid),
            sa.Column("reviewed_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="CASCADE", name="fk_vendor_documents_vendor"),
            sa.CheckConstraint("status in ('pending','accepted','rejected')", name="ck_vendor_documents_status"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE vendor_documents ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE vendor_documents FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON vendor_documents")
        op.execute(
            "CREATE POLICY tenant_isolation ON vendor_documents "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("vendor_documents")
