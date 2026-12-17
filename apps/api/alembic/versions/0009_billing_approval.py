"""tenant approval, subscription invoices and reminders

Revision ID: 0009
Revises: 0008

tenants.approved_at is guarded because baseline 0001 is built from the current models, so a fresh database
already has the column (this goes away when 0001 is rewritten as explicit DDL). Existing stores are treated
as approved so turning approval on later never unpublishes anyone.
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_UNFINISHED = "status in ('open','pending','review')"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "approved_at" not in {c["name"] for c in inspector.get_columns("tenants")}:
        op.add_column("tenants", sa.Column("approved_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE tenants SET approved_at = created_at WHERE approved_at IS NULL")

    now = sa.func.now()
    op.create_table(
        "invoices",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("plan_id", sa.Uuid, sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("cycle", sa.String(10), nullable=False),
        sa.Column("amount_minor", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="KES"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("phone", sa.String(20)),
        sa.Column("merchant_request_id", sa.String(64)),
        sa.Column("checkout_request_id", sa.String(64)),
        sa.Column("mpesa_receipt", sa.String(32)),
        sa.Column("result_code", sa.Integer),
        sa.Column("result_desc", sa.String(300)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.CheckConstraint("status in ('open','pending','review','paid','void')", name="ck_invoices_status"),
        sa.CheckConstraint("amount_minor > 0", name="ck_invoices_amount_positive"),
        sa.CheckConstraint("cycle in ('monthly','annual')", name="ck_invoices_cycle"),
        sa.UniqueConstraint("checkout_request_id", name="uq_invoices_checkout_request"),
        sa.UniqueConstraint("mpesa_receipt", name="uq_invoices_receipt"),
    )
    op.create_index("uq_invoices_one_unfinished", "invoices", ["tenant_id"], unique=True,
                    postgresql_where=sa.text(_UNFINISHED), sqlite_where=sa.text(_UNFINISHED))
    op.create_table(
        "subscription_reminders",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("due_key", sa.String(32), nullable=False),
        sa.Column("offset_days", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("tenant_id", "due_key", "offset_days", name="uq_subscription_reminder"),
    )


def downgrade() -> None:
    op.drop_table("subscription_reminders")
    op.drop_table("invoices")
    op.drop_column("tenants", "approved_at")
