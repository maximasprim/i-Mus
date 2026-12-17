"""discount codes: promotions, redemptions, and the discount on orders

Revision ID: 0014
Revises: 0013
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_POLICY = (
    "CREATE POLICY tenant_isolation ON {t} "
    "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
)


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "promotions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("value", sa.Integer, nullable=False),
        sa.Column("min_subtotal_minor", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_uses", sa.Integer),
        sa.Column("per_customer_limit", sa.Integer),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("times_used", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "id", name="uq_promotions_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_promotions_tenant_code"),
        sa.CheckConstraint("kind in ('percent','fixed')", name="ck_promotions_kind"),
        sa.CheckConstraint("value > 0", name="ck_promotions_value"),
        sa.CheckConstraint("times_used >= 0", name="ck_promotions_used_nonneg"),
        sa.CheckConstraint("max_uses IS NULL OR times_used <= max_uses", name="ck_promotions_max_uses"),
    )
    op.create_table(
        "promotion_redemptions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("promotion_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_id", sa.Uuid, nullable=False),
        sa.Column("phone", sa.String(20), nullable=False, index=True),
        sa.Column("amount_minor", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="applied"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "order_id", name="uq_redemption_order"),
        sa.ForeignKeyConstraint(["tenant_id", "promotion_id"], ["promotions.tenant_id", "promotions.id"], name="fk_redemption_promotion"),
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_redemption_order"),
        sa.CheckConstraint("status in ('applied','released')", name="ck_redemption_status"),
    )
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("discount_minor", sa.Integer, nullable=False, server_default="0"))
        batch.add_column(sa.Column("promotion_code", sa.String(30), nullable=True))
        batch.create_check_constraint("ck_orders_discount_range", "discount_minor >= 0 AND discount_minor <= subtotal_minor")
    if op.get_bind().dialect.name == "postgresql":
        for t in ("promotions", "promotion_redemptions"):
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(_POLICY.format(t=t))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("ck_orders_discount_range", type_="check")
        batch.drop_column("promotion_code")
        batch.drop_column("discount_minor")
    op.drop_table("promotion_redemptions")
    op.drop_table("promotions")
