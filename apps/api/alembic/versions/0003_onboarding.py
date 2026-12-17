"""onboarding: tenant settings, published_at, tenant_onboarding

Revision ID: 0003
Revises: 0002

Guards check for existing columns/tables because baseline 0001 is built from the models and so
already contains anything added to them before it ran. 0001 will be rewritten as explicit DDL
before the first real deployment, after which these guards can go.
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("tenants")}

    if "settings" not in cols:
        op.add_column("tenants", sa.Column("settings", sa.JSON, nullable=False, server_default=sa.text("'{}'")))
    if "published_at" not in cols:
        op.add_column("tenants", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
        # Stores that existed before publishing was introduced stay live.
        op.execute("UPDATE tenants SET published_at = created_at")

    if "tenant_onboarding" not in insp.get_table_names():
        op.create_table(
            "tenant_onboarding",
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), primary_key=True),
            sa.Column("current_step", sa.String(30), nullable=False, server_default="profile"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    op.drop_table("tenant_onboarding")
    op.drop_column("tenants", "published_at")
    op.drop_column("tenants", "settings")
