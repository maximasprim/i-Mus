"""Product reviews

Revision ID: 0041
Revises: 0040
"""
import sqlalchemy as sa
from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("product_reviews"):
        op.create_table(
            "product_reviews",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("tenant_id", sa.Uuid, nullable=False, index=True),
            sa.Column("product_id", sa.Uuid, nullable=False, index=True),
            sa.Column("shopper_id", sa.Uuid, nullable=False, index=True),
            sa.Column("order_id", sa.Uuid),
            sa.Column("rating", sa.Integer, nullable=False),
            sa.Column("title", sa.String(100), nullable=False, server_default=""),
            sa.Column("body", sa.Text, nullable=False, server_default=""),
            sa.Column("author", sa.String(60), nullable=False, server_default="Customer"),
            sa.Column("status", sa.String(10), nullable=False, server_default="pending", index=True),
            sa.Column("seller_reply", sa.String(1000)),
            sa.Column("moderated_by", sa.Uuid),
            sa.Column("moderated_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tenant_id", "product_id", "shopper_id", name="uq_product_reviews_one_per_shopper"),
            sa.CheckConstraint("rating between 1 and 5", name="ck_product_reviews_rating"),
            sa.CheckConstraint("status in ('pending','published','rejected')", name="ck_product_reviews_status"),
            sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["products.tenant_id", "products.id"], ondelete="CASCADE", name="fk_product_reviews_product"),
            sa.ForeignKeyConstraint(["tenant_id", "shopper_id"], ["shopper_accounts.tenant_id", "shopper_accounts.id"], ondelete="CASCADE", name="fk_product_reviews_shopper"),
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE product_reviews ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE product_reviews FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON product_reviews")
        op.execute(
            "CREATE POLICY tenant_isolation ON product_reviews "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("product_reviews")
