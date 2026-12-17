"""Product details: barcode, brand, manufacturer, compare-at and cost price, weight and size

Revision ID: 0042
Revises: 0041
"""
import sqlalchemy as sa
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

COLUMNS = (
    ("compare_at_price_minor", sa.Integer()), ("cost_price_minor", sa.Integer()), ("barcode", sa.String(32)), ("brand", sa.String(80)), ("manufacturer", sa.String(120)),
    ("weight_grams", sa.Integer()), ("length_mm", sa.Integer()), ("width_mm", sa.Integer()), ("height_mm", sa.Integer()),
)


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    with op.batch_alter_table("products") as batch:
        for name, kind in COLUMNS:
            if name not in have:
                batch.add_column(sa.Column(name, kind, nullable=True))
    existing = {u["name"] for u in sa.inspect(op.get_bind()).get_unique_constraints("products")}
    if "uq_products_tenant_barcode" not in existing:
        with op.batch_alter_table("products") as batch:
            batch.create_unique_constraint("uq_products_tenant_barcode", ["tenant_id", "barcode"])


def downgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("uq_products_tenant_barcode", type_="unique")
        for name, _ in COLUMNS:
            batch.drop_column(name)
