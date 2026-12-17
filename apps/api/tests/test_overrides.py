"""Per-shop plan overrides. Written, not run."""
from tests.conftest import API, make_platform_user, make_product, make_superadmin, make_tenant, set_plan, signup


def put(client, headers, tid, body):
    return client.put(f"{API}/admin/tenants/{tid}/overrides", json=body, headers=headers)


def test_override_grants_the_marketplace_to_a_starter_shop(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "mall")
    set_plan(db_session_factory, tid, "starter")
    assert client.get(f"{API}/tenants/{tid}/vendors", headers=owner).json()["enabled"] is False
    r = put(client, root, tid, {"features": {"marketplace": True}})
    assert r.status_code == 200, r.text
    assert r.json()["effective"]["features"]["marketplace"] is True
    assert client.get(f"{API}/tenants/{tid}/vendors", headers=owner).json()["enabled"] is True


def test_override_changes_a_limit_and_clearing_restores_the_plan(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "farm")
    set_plan(db_session_factory, tid, "starter")  # 25 products
    put(client, root, tid, {"limits": {"max_products": 1}})
    make_product(client, owner, tid, "one")
    assert client.post(f"{API}/tenants/{tid}/products", json={"name": "Two", "slug": "two", "price_minor": 1}, headers=owner).status_code == 403
    put(client, root, tid, {})
    assert client.post(f"{API}/tenants/{tid}/products", json={"name": "Two", "slug": "two", "price_minor": 1}, headers=owner).status_code == 201
    assert client.get(f"{API}/admin/tenants/{tid}/overrides", headers=root).json()["overrides"] == {"features": {}, "limits": {}}


def test_null_limit_means_unlimited(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "farm")
    set_plan(db_session_factory, tid, "starter")
    r = put(client, root, tid, {"limits": {"max_products": None}})
    assert r.json()["effective"]["limits"]["max_products"] is None


def test_invalid_overrides_are_refused_and_change_nothing(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "farm")
    assert put(client, root, tid, {"features": {"nonsense": True}}).status_code == 422
    assert put(client, root, tid, {"limits": {"max_staff": -3}}).status_code == 422
    assert client.get(f"{API}/admin/tenants/{tid}/overrides", headers=root).json()["overrides"] == {"features": {}, "limits": {}}


def test_only_superadmin_sets_and_billing_admin_may_read(client, db_session_factory):
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "farm")
    billing = make_platform_user(client, db_session_factory, "billing_admin", "bill@example.com")
    assert put(client, billing, tid, {"features": {"marketplace": True}}).status_code == 403
    assert client.get(f"{API}/admin/tenants/{tid}/overrides", headers=billing).status_code == 200
    assert put(client, owner, tid, {}).status_code == 403
    assert client.get(f"{API}/admin/tenants/{tid}/overrides", headers=owner).status_code == 403


def test_cancelled_subscription_ignores_overrides(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "farm")
    put(client, root, tid, {"limits": {"max_products": 500}})
    set_plan(db_session_factory, tid, "starter", status="cancelled")
    assert client.get(f"{API}/admin/tenants/{tid}/overrides", headers=root).json()["effective"]["limits"]["max_products"] == 0
