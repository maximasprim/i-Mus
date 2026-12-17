"""background product import jobs

Revision ID: 0035
Revises: 0034
"""
import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("import_jobs"):
        op.create_table(
            "import_jobs",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("user_id", sa.Uuid),
            sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
            sa.Column("csv", sa.Text),
            sa.Column("skip_invalid", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("total_rows", sa.Integer, nullable=False, server_default="0"),
            sa.Column("created", sa.Integer, nullable=False, server_default="0"),
            sa.Column("skipped", sa.Integer, nullable=False, server_default="0"),
            sa.Column("invalid_rows", sa.Integer, nullable=False, server_default="0"),
            sa.Column("errors", sa.JSON, nullable=False, server_default="[]"),
            sa.Column("message", sa.String(300), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("finished_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint("status in ('queued','running','done','failed')", name="ck_import_jobs_status"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE import_jobs ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE import_jobs FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON import_jobs")
        op.execute(
            "CREATE POLICY tenant_isolation ON import_jobs "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("import_jobs")
