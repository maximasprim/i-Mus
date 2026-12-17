"""Row-level security checks that only make sense on real Postgres.

Skipped unless TEST_POSTGRES_URL points at an EMPTY scratch database owned by a superuser, e.g.
    TEST_POSTGRES_URL=postgresql+psycopg://postgres:postgres@localhost:5432/rls_test pytest tests/test_rls_postgres.py

The test migrates that database itself (alembic upgrade head), probes it as a non-superuser role (a superuser skips RLS,
which is why a passing run as the dev compose user proves nothing), and finally runs downgrade base / upgrade head.
Never point it at a database you care about: it drops and recreates the schema's tables via alembic.
"""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

PG_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")

API_DIR = Path(__file__).resolve().parents[1]
PROBE_ROLE = "rls_probe"

# Tables that hold a tenant_id but are deliberately NOT row-secured: they are read before a shop is known
# (login, domain lookup, membership checks) or are platform-side records. Anything new must be added here on purpose.
NO_RLS_ALLOWED = {
    "memberships", "tenant_domains", "tenant_onboarding", "audit_events",
    "subscriptions", "invoices", "subscription_reminders",
}


def _alembic(*args: str) -> None:
    env = {**os.environ, "DATABASE_URL": PG_URL}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API_DIR, env=env, capture_output=True, text=True)
    assert r.returncode == 0, f"alembic {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}"


@pytest.fixture(scope="module")
def engine():
    from sqlalchemy import create_engine

    eng = create_engine(PG_URL)
    _alembic("upgrade", "head")
    with eng.begin() as c:
        exists = c.exec_driver_sql(f"SELECT 1 FROM pg_roles WHERE rolname = '{PROBE_ROLE}'").scalar()
        if not exists:
            c.exec_driver_sql(f"CREATE ROLE {PROBE_ROLE} NOSUPERUSER NOBYPASSRLS NOLOGIN")
        c.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {PROBE_ROLE}")
        c.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {PROBE_ROLE}")
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def two_shops(engine):
    """Seeds one product in each of two shops as the owner (owners/superusers skip RLS, so this works)."""
    from sqlalchemy.orm import Session

    from app.catalog.models import Product
    from app.tenancy.models import Tenant

    suffix = uuid.uuid4().hex[:8]
    with Session(engine) as db:
        a = Tenant(slug=f"a{suffix}", name="Shop A")
        b = Tenant(slug=f"b{suffix}", name="Shop B")
        db.add_all([a, b])
        db.flush()
        db.add_all([
            Product(tenant_id=a.id, name="A item", slug="a-item", price_minor=100),
            Product(tenant_id=b.id, name="B item", slug="b-item", price_minor=200),
        ])
        db.commit()
        ids = (a.id, b.id)
    return ids


def _as_probe(conn):
    conn.exec_driver_sql(f"SET LOCAL ROLE {PROBE_ROLE}")


def test_probe_role_is_not_privileged(engine):
    with engine.begin() as c:
        _as_probe(c)
        row = c.exec_driver_sql(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ).one()
        assert row == (False, False)


def test_no_scope_sees_nothing(engine, two_shops):
    with engine.begin() as c:
        _as_probe(c)
        assert c.exec_driver_sql("SELECT count(*) FROM products").scalar() == 0


def test_scope_shows_only_own_rows(engine, two_shops):
    a, b = two_shops
    with engine.begin() as c:
        _as_probe(c)
        c.exec_driver_sql(f"SELECT set_config('app.tenant_id', '{a}', true)")
        names = [r[0] for r in c.exec_driver_sql("SELECT name FROM products").all()]
        assert names == ["A item"]


def test_cannot_insert_into_another_shop(engine, two_shops):
    from sqlalchemy.exc import DBAPIError

    a, b = two_shops
    with pytest.raises(DBAPIError):
        with engine.begin() as c:
            _as_probe(c)
            c.exec_driver_sql(f"SELECT set_config('app.tenant_id', '{a}', true)")
            c.exec_driver_sql(
                "INSERT INTO products (id, tenant_id, name, slug, price_minor, currency, status, track_inventory, created_at, updated_at) "
                f"VALUES ('{uuid.uuid4()}', '{b}', 'Sneaky', 'sneaky', 1, 'KES', 'draft', false, now(), now())"
            )


def test_platform_read_allows_select_but_not_insert(engine, two_shops):
    from sqlalchemy.exc import DBAPIError

    a, b = two_shops
    with engine.begin() as c:
        _as_probe(c)
        c.exec_driver_sql("SELECT set_config('app.platform_read', 'on', true)")
        assert c.exec_driver_sql("SELECT count(*) FROM products").scalar() >= 2
    with pytest.raises(DBAPIError):
        with engine.begin() as c:
            _as_probe(c)
            c.exec_driver_sql("SELECT set_config('app.platform_read', 'on', true)")
            c.exec_driver_sql(
                "INSERT INTO products (id, tenant_id, name, slug, price_minor, currency, status, track_inventory, created_at, updated_at) "
                f"VALUES ('{uuid.uuid4()}', '{a}', 'Platform write', 'pw', 1, 'KES', 'draft', false, now(), now())"
            )


def test_every_tenant_table_is_secured_or_allowlisted(engine):
    with engine.connect() as c:
        rows = c.exec_driver_sql(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid AND p.polname = 'tenant_isolation')
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
            WHERE c.relkind = 'r'
              AND EXISTS (SELECT 1 FROM information_schema.columns k
                          WHERE k.table_schema = 'public' AND k.table_name = c.relname AND k.column_name = 'tenant_id')
            """
        ).all()
    unsecured = [
        name for name, rls, forced, policy in rows
        if name not in NO_RLS_ALLOWED and not (rls and forced and policy)
    ]
    assert unsecured == [], f"tables with tenant_id but no forced tenant_isolation policy: {unsecured}"


def test_migrations_round_trip(engine):
    engine.dispose()
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
