import os

# Must be set before the app package is imported.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123"
os.environ["PLATFORM_DOMAIN"] = "shop.test"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db_models  # noqa: F401
from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.payments.daraja import DarajaError, get_daraja
from app.billing.seed import ensure_default_plans
from app.core.db import Base, get_db
from app.main import app


@pytest.fixture()
def db_session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        ensure_default_plans(db)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(db_session_factory):
    def override():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    limiter.reset()  # sign-in is rate limited per address and per email; every test starts with a clean slate
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    limiter.reset()


API = "/api/v1"


def signup(client: TestClient, email: str, name: str = "Test User") -> dict:
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "correct-horse-battery", "full_name": name})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def make_tenant(client: TestClient, headers: dict, slug: str, name: str | None = None) -> str:
    r = client.post(f"{API}/tenants", json={"name": name or slug.title(), "slug": slug}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def make_product(client: TestClient, headers: dict, tenant_id: str, slug: str = "tomatoes", **extra) -> dict:
    body = {"name": slug.title(), "slug": slug, "price_minor": 15000, **extra}
    r = client.post(f"{API}/tenants/{tenant_id}/products", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def set_plan(factory, tenant_id: str, plan_code: str, status: str = "active") -> None:
    """Test helper: put a tenant on a plan directly in the database."""
    import uuid

    from app.billing.service import assign_plan

    with factory() as db:
        assign_plan(db, uuid.UUID(tenant_id), plan_code, status)
        db.commit()


def make_superadmin(client: TestClient, factory, email: str = "root@example.com") -> dict:
    from app.iam.models import User

    headers = signup(client, email)
    with factory() as db:
        db.query(User).filter(User.email == email).one().platform_role = "superadmin"
        db.commit()
    return headers


def publish_tenant(factory, tenant_id: str) -> None:
    """Test helper: mark a store as published (the public API path is covered in test_onboarding)."""
    import uuid

    from app.core.db import utcnow
    from app.tenancy.models import Tenant

    with factory() as db:
        db.get(Tenant, uuid.UUID(tenant_id)).published_at = utcnow()
        db.commit()


def make_platform_user(client: TestClient, factory, role: str, email: str) -> dict:
    from app.iam.models import User

    headers = signup(client, email)
    with factory() as db:
        db.query(User).filter(User.email == email).one().platform_role = role
        db.commit()
    return headers


# ---------- fake Daraja (shared by payments, worker and refund tests) ----------
SECRET = "cb-secret-for-tests"


class FakeDaraja:
    def __init__(self) -> None:
        self.configured = True
        self.fail = False
        self.calls: list[dict] = []
        self.queries: list[str] = []
        self.query_result = {"result_code": None, "result_desc": "Still processing"}
        self.query_exc: Exception | None = None

    def stk_query(self, checkout_request_id):
        self.queries.append(checkout_request_id)
        if self.query_exc:
            raise self.query_exc
        return self.query_result

    def stk_push(self, **kw):
        if self.fail:
            raise DarajaError("Could not reach M-Pesa")
        self.calls.append(kw)
        n = len(self.calls)
        return {"merchant_request_id": f"m-{n}", "checkout_request_id": f"ws_CO_{n}"}


@pytest.fixture()
def daraja(client, monkeypatch):
    limiter.reset()
    fake = FakeDaraja()
    app.dependency_overrides[get_daraja] = lambda: fake
    patched = get_settings().model_copy(update={"mpesa_callback_secret": SECRET, "mpesa_callback_base_url": "https://api.test"})
    monkeypatch.setattr("app.payments.routes.get_settings", lambda: patched)
    monkeypatch.setattr("app.billing.routes.get_settings", lambda: patched)
    yield fake
    limiter.reset()


