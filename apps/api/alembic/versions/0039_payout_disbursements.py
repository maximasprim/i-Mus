"""M-Pesa B2C disbursement attempts for seller payouts

Revision ID: 0039
Revises: 0038
"""
import sqlalchemy as sa
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

LIVE = "status in ('initiated','accepted','succeeded','unknown','needs_review')"


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("payout_disbursements"):
        op.create_table(
            "payout_disbursements",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, index=True),
            sa.Column("payout_id", sa.Uuid, sa.ForeignKey("vendor_payouts.id"), nullable=False, index=True),
            sa.Column("originator_id", sa.String(64), nullable=False, unique=True),
            sa.Column("conversation_id", sa.String(64)),
            sa.Column("phone", sa.String(12), nullable=False),
            sa.Column("amount_minor", sa.Integer, nullable=False),
            sa.Column("status", sa.String(14), nullable=False, server_default="initiated"),
            sa.Column("result_code", sa.Integer),
            sa.Column("result_desc", sa.String(300), nullable=False, server_default=""),
            sa.Column("receipt", sa.String(32)),
            sa.Column("requested_by_user_id", sa.Uuid),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("status in ('initiated','accepted','succeeded','failed','unknown','needs_review')", name="ck_disbursements_status"),
            sa.CheckConstraint("amount_minor > 0", name="ck_disbursements_positive"),
        )
        op.create_index("uq_disbursements_live", "payout_disbursements", ["payout_id"], unique=True, postgresql_where=sa.text(LIVE), sqlite_where=sa.text(LIVE))
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE payout_disbursements ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE payout_disbursements FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON payout_disbursements")
        op.execute(
            "CREATE POLICY tenant_isolation ON payout_disbursements "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("payout_disbursements")
