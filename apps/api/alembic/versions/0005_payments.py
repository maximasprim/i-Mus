"""payment attempts (M-Pesa STK Push)

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "payment_attempts",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
        sa.Column("order_id", sa.Uuid, nullable=False, index=True),
        sa.Column("provider", sa.String(20), nullable=False, server_default="mpesa"),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("amount_minor", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("merchant_request_id", sa.String(64)),
        sa.Column("checkout_request_id", sa.String(64)),
        sa.Column("mpesa_receipt", sa.String(32)),
        sa.Column("result_code", sa.Integer),
        sa.Column("result_desc", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_payment_order"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_payment_attempts_tenant_id"),
        sa.UniqueConstraint("checkout_request_id", name="uq_payment_checkout_request"),
        sa.UniqueConstraint("mpesa_receipt", name="uq_payment_receipt"),
        sa.CheckConstraint("status in ('pending','succeeded','failed','needs_review')", name="ck_payment_status"),
        sa.CheckConstraint("amount_minor > 0", name="ck_payment_amount_positive"),
    )
    op.create_index("uq_payment_one_pending", "payment_attempts", ["order_id"], unique=True,
                    postgresql_where=sa.text("status = 'pending'"), sqlite_where=sa.text("status = 'pending'"))
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE payment_attempts ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE payment_attempts FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON payment_attempts "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("payment_attempts")
