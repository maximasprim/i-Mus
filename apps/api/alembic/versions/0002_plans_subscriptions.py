"""plans and subscriptions

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    plans = op.create_table(
        "plans",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="KES"),
        sa.Column("price_monthly_minor", sa.Integer, nullable=False, server_default="0"),
        sa.Column("price_annual_minor", sa.Integer, nullable=False, server_default="0"),
        sa.Column("trial_days", sa.Integer, nullable=False, server_default="0"),
        sa.Column("limits", sa.JSON, nullable=False),
        sa.Column("features", sa.JSON, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, unique=True),
        sa.Column("plan_id", sa.Uuid, sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status in ('trialing','active','past_due','cancelled')", name="ck_subscriptions_status"),
    )

    import uuid

    op.bulk_insert(
        plans,
        [
            {"id": uuid.uuid4(), "code": "starter", "name": "Starter", "currency": "KES", "price_monthly_minor": 0,
             "price_annual_minor": 0, "trial_days": 0, "limits": {"max_products": 25, "max_staff": 1}, "features": {}, "is_active": True},
            {"id": uuid.uuid4(), "code": "growth", "name": "Growth", "currency": "KES", "price_monthly_minor": 250000,
             "price_annual_minor": 2500000, "trial_days": 14, "limits": {"max_products": 1000, "max_staff": 5},
             "features": {"custom_domain": True}, "is_active": True},
            {"id": uuid.uuid4(), "code": "scale", "name": "Scale", "currency": "KES", "price_monthly_minor": 900000,
             "price_annual_minor": 9000000, "trial_days": 14, "limits": {"max_products": None, "max_staff": 25},
             "features": {"custom_domain": True, "marketplace": True}, "is_active": True},
        ],
    )

    # Tenants that predate plans start on the free tier.
    op.execute(
        "INSERT INTO subscriptions (id, tenant_id, plan_id, status) "
        "SELECT gen_random_uuid(), t.id, (SELECT id FROM plans WHERE code = 'starter'), 'active' FROM tenants t"
        if op.get_bind().dialect.name == "postgresql"
        else "SELECT 1"
    )


def downgrade() -> None:
    op.drop_table("subscriptions")
    op.drop_table("plans")
