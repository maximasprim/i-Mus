"""Loyalty points and referrals

Revision ID: 0047
Revises: 0046
"""
import sqlalchemy as sa
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

TABLES = ("loyalty_entries", "loyalty_redemptions", "referral_codes", "referrals")


def _fk(cols: list[str], ref: list[str]) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(cols, ref, ondelete="CASCADE")


def upgrade() -> None:
    bind = op.get_bind()
    have = set(sa.inspect(bind).get_table_names())
    S = ["shopper_accounts.tenant_id", "shopper_accounts.id"]
    if "loyalty_entries" not in have:
        op.create_table(
            "loyalty_entries",
            sa.Column("id", sa.Uuid, primary_key=True), sa.Column("tenant_id", sa.Uuid, nullable=False, index=True), sa.Column("shopper_id", sa.Uuid, nullable=False, index=True),
            sa.Column("kind", sa.String(10), nullable=False), sa.Column("points", sa.Integer, nullable=False), sa.Column("ref", sa.String(100), nullable=False),
            sa.Column("order_id", sa.Uuid), sa.Column("note", sa.String(200), nullable=False, server_default=""), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            _fk(["tenant_id", "shopper_id"], S), sa.UniqueConstraint("tenant_id", "ref", name="uq_loyalty_entries_ref"),
        )
    if "loyalty_redemptions" not in have:
        op.create_table(
            "loyalty_redemptions",
            sa.Column("id", sa.Uuid, primary_key=True), sa.Column("tenant_id", sa.Uuid, nullable=False, index=True), sa.Column("shopper_id", sa.Uuid, nullable=False, index=True),
            sa.Column("promotion_id", sa.Uuid, nullable=False), sa.Column("code", sa.String(30), nullable=False), sa.Column("points", sa.Integer, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), _fk(["tenant_id", "shopper_id"], S),
        )
    if "referral_codes" not in have:
        op.create_table(
            "referral_codes",
            sa.Column("id", sa.Uuid, primary_key=True), sa.Column("tenant_id", sa.Uuid, nullable=False, index=True), sa.Column("shopper_id", sa.Uuid, nullable=False), sa.Column("code", sa.String(20), nullable=False),
            _fk(["tenant_id", "shopper_id"], S), sa.UniqueConstraint("tenant_id", "shopper_id", name="uq_referral_codes_shopper"), sa.UniqueConstraint("tenant_id", "code", name="uq_referral_codes_code"),
        )
    if "referrals" not in have:
        op.create_table(
            "referrals",
            sa.Column("id", sa.Uuid, primary_key=True), sa.Column("tenant_id", sa.Uuid, nullable=False, index=True), sa.Column("referrer_id", sa.Uuid, nullable=False, index=True), sa.Column("referred_id", sa.Uuid, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="pending"), sa.Column("order_id", sa.Uuid), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("rewarded_at", sa.DateTime(timezone=True)),
            _fk(["tenant_id", "referrer_id"], S), _fk(["tenant_id", "referred_id"], S), sa.UniqueConstraint("tenant_id", "referred_id", name="uq_referrals_referred"),
        )
    if bind.dialect.name == "postgresql":
        for t in TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {t} "
                "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
                "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
            )


def downgrade() -> None:
    for t in reversed(TABLES):
        op.drop_table(t)
