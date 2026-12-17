"""Superadmin creates a shop for an owner who has already registered. Written, not run."""
from tests.conftest import API, make_platform_user, make_superadmin, signup


def create(client, headers, **over):
    body = {"name": "Green Farm", "slug": "green-farm", "owner_email": "owner@example.com", **over}
    return client.post(f"{API}/admin/tenants", json=body, headers=headers)


def test_superadmin_creates_a_shop_and_the_owner_can_use_it(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "owner@example.com")
    r = create(client, root, plan_code="growth")
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    mine = client.get(f"{API}/tenants", headers=owner).json()
    assert [(t["slug"], t["role_key"], t["status"]) for t in mine] == [("green-farm", "owner", "active")]
    detail = client.get(f"{API}/admin/tenants/{tid}", headers=root).json()
    assert detail["subscription"]["plan_code"] == "growth"
    assert detail["member_count"] == 1
    audit = client.get(f"{API}/admin/audit", headers=root).json()
    assert any(e["action"] == "tenant.created_by_staff" for e in audit["items"])


def test_shop_is_approved_at_once(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    signup(client, "owner@example.com")
    tid = create(client, root).json()["id"]
    assert client.get(f"{API}/admin/tenants/{tid}", headers=root).json()["approved_at"]


def test_owner_must_already_have_an_account(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    assert create(client, root).status_code == 404


def test_slug_rules_and_duplicates(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    signup(client, "owner@example.com")
    assert create(client, root, slug="admin").status_code == 422
    assert create(client, root, slug="Bad Slug!").status_code == 422
    assert create(client, root).status_code == 201
    assert create(client, root).status_code == 409


def test_unknown_plan_is_refused(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    signup(client, "owner@example.com")
    assert create(client, root, plan_code="platinum").status_code == 422
    assert client.get(f"{API}/tenants", headers=signup(client, "owner2@example.com")).json() == []


def test_only_superadmin_can_do_it(client, db_session_factory):
    ops = make_platform_user(client, db_session_factory, "platform_ops", "ops@example.com")
    signup(client, "owner@example.com")
    assert create(client, ops).status_code == 403
    regular = signup(client, "regular@example.com")
    assert create(client, regular).status_code == 403
    assert client.post(f"{API}/admin/tenants", json={"name": "X", "slug": "xxx", "owner_email": "owner@example.com"}).status_code == 401
