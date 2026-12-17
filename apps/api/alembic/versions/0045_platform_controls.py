"""Platform settings, feature flags, and read access to money tables for platform analytics

Revision ID: 0045
Revises: 0044
"""
import sqlalchemy as sa
from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

# Tables the platform analytics read across all shops. The policy only opens SELECT, and only when a platform route set app.platform_read.
READ_TABLES = ("orders", "ledger_entries", "payment_attempts", "vendor_payouts", "ai_usage")


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("platform_settings"):
        op.create_table(
            "platform_settings",
            sa.Column("key", sa.String(40), primary_key=True),
            sa.Column("value", sa.JSON, nullable=False),
            sa.Column("updated_by", sa.Uuid),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    if not insp.has_table("feature_flags"):
        op.create_table(
            "feature_flags",
            sa.Column("key", sa.String(40), primary_key=True),
            sa.Column("description", sa.String(200), nullable=False, server_default=""),
            sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("rollout_pct", sa.Integer, nullable=False, server_default="0"),
            sa.Column("allow_tenants", sa.JSON, nullable=False),
            sa.Column("deny_tenants", sa.JSON, nullable=False),
            sa.Column("updated_by", sa.Uuid),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("rollout_pct between 0 and 100", name="ck_flags_rollout"),
        )
    if bind.dialect.name == "postgresql":
        for t in READ_TABLES:
            op.execute(f"DROP POLICY IF EXISTS platform_read ON {t}")
            op.execute(f"CREATE POLICY platform_read ON {t} FOR SELECT USING (current_setting('app.platform_read', true) = 'on')")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for t in READ_TABLES:
            op.execute(f"DROP POLICY IF EXISTS platform_read ON {t}")
    op.drop_table("feature_flags")
    op.drop_table("platform_settings")
