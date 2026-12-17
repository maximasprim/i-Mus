"""foundation: tenancy, iam, catalog engine, audit

Revision ID: 0001
Revises:

This baseline creates tables from the models as they stand at the foundation slice.
Every later migration is written explicitly (op.create_table / op.add_column) so history
stays reproducible even as the models evolve.
"""
from alembic import op

import app.db_models  # noqa: F401
from app.core.db import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Tenant-owned data tables. Control-plane tables (users, tenants, memberships,
# tenant_domains) are looked up *before* a tenant context exists, so they are not RLS-scoped.
FOUNDATION_TABLES = (
    "users", "tenants", "tenant_domains", "memberships", "categories", "attribute_definitions",
    "category_attributes", "products", "product_attribute_values", "audit_events",
)

RLS_TABLES = (
    "categories",
    "attribute_definitions",
    "category_attributes",
    "products",
    "product_attribute_values",
)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind, tables=[Base.metadata.tables[n] for n in FOUNDATION_TABLES])

    if bind.dialect.name == "postgresql":
        for table in RLS_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {table} "
                f"USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
                f"WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    Base.metadata.drop_all(bind, tables=[Base.metadata.tables[n] for n in FOUNDATION_TABLES])
