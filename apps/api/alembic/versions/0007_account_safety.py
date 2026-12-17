"""password reset, email verification and the email outbox

Revision ID: 0007
Revises: 0006

The users columns are guarded because baseline 0001 is built from the current models, so a fresh database
already has them (this goes away when 0001 is rewritten as explicit DDL).
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    have = {c["name"] for c in inspector.get_columns("users")}
    if "token_version" not in have:
        op.add_column("users", sa.Column("token_version", sa.Integer, nullable=False, server_default="0"))
    if "email_verified_at" not in have:
        op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))

    tables = set(inspector.get_table_names())
    if "auth_tokens" not in tables:
        op.create_table(
            "auth_tokens",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=False),
            sa.Column("purpose", sa.String(20), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("purpose in ('password_reset','email_verify')", name="ck_auth_tokens_purpose"),
        )
        op.create_index("ix_auth_tokens_user_purpose", "auth_tokens", ["user_id", "purpose"])
    if "email_outbox" not in tables:
        op.create_table(
            "email_outbox",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("to_email", sa.String(320), nullable=False),
            sa.Column("subject", sa.String(200), nullable=False),
            sa.Column("body", sa.Text, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
            sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("sent_at", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.String(300)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("status in ('queued','sent','failed')", name="ck_email_outbox_status"),
        )
        op.create_index("ix_email_outbox_due", "email_outbox", ["status", "next_attempt_at"])


def downgrade() -> None:
    op.drop_table("email_outbox")
    op.drop_table("auth_tokens")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "token_version")
