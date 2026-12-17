"""product search text: seo_title, seo_description, tags, keywords

Revision ID: 0024
Revises: 0023

On a fresh install migration 0001 builds `products` from the current model, so these columns may already exist; each is
added only when missing.
"""
import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

COLUMNS = (
    ("seo_title", lambda: sa.Column("seo_title", sa.String(120), nullable=True)),
    ("seo_description", lambda: sa.Column("seo_description", sa.String(320), nullable=True)),
    ("tags", lambda: sa.Column("tags", sa.JSON, nullable=True)),
    ("keywords", lambda: sa.Column("keywords", sa.JSON, nullable=True)),
)


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("products")}
    for name, make in COLUMNS:
        if name not in existing:
            op.add_column("products", make())


def downgrade() -> None:
    # Left in place: migration 0001's downgrade drops the whole table, and dropping columns on SQLite is not portable.
    pass
