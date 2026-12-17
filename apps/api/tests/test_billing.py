from tests.conftest import API, make_product, make_superadmin, make_tenant, set_plan, signup


def test_public_plans_come_from_the_database(client):
    r = client.get(f"{API}/plans")
    assert r.status_code == 200
    assert [p["code"] for p in r.json()] == ["starter", "growth", "scale"]


def test_new_tenant_starts_on_starter(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    sub = client.get(f"{API}/tenants/{tid}/subscription", headers=h).json()
    assert sub["plan_code"] == "starter" and sub["limits"]["max_products"] == 25


def test_other_tenant_cannot_read_subscription(client):
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    a_id = make_tenant(client, a, "farm-a")
    make_tenant(client, b, "shoes-b")
    assert client.get(f"{API}/tenants/{a_id}/subscription", headers=b).status_code == 404


def test_product_limit_enforced_on_server_and_scoped_per_tenant(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    r = client.post(
        f"{API}/admin/plans",
        json={"code": "tiny", "name": "Tiny", "price_monthly_minor": 0, "price_annual_minor": 0, "limits": {"max_products": 2}},
        headers=root,
    )
    assert r.status_code == 201, r.text

    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    a_id = make_tenant(client, a, "farm-a")
    b_id = make_tenant(client, b, "shoes-b")
    assert client.put(f"{API}/admin/tenants/{a_id}/plan", json={"plan_code": "tiny"}, headers=root).status_code == 200

    first = make_product(client, a, a_id, slug="one")
    make_product(client, a, a_id, slug="two")
    r = client.post(f"{API}/tenants/{a_id}/products", json={"name": "3", "slug": "three", "price_minor": 1}, headers=a)
    assert r.status_code == 403 and r.json()["error"]["detail"]["code"] == "plan_limit_reached"

    # tenant B is on starter (25) and unaffected by A's limit
    for i in range(3):
        make_product(client, b, b_id, slug=f"p{i}")

    # archiving frees a slot
    assert client.delete(f"{API}/tenants/{a_id}/products/{first['id']}", headers=a).status_code == 204
    make_product(client, a, a_id, slug="three")


def test_unlimited_plan_has_no_product_cap(client, db_session_factory):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    set_plan(db_session_factory, tid, "scale")
    ent = client.get(f"{API}/tenants/{tid}/subscription", headers=h).json()
    assert ent["limits"]["max_products"] is None


def test_staff_limit_and_custom_domain_gated_by_plan(client):
    owner = signup(client, "owner@example.com")
    signup(client, "staff@example.com")
    tid = make_tenant(client, owner, "farm")

    r = client.post(f"{API}/tenants/{tid}/members", json={"email": "staff@example.com", "role_key": "analyst"}, headers=owner)
    assert r.status_code == 403 and r.json()["error"]["detail"]["code"] == "plan_limit_reached"

    r = client.post(f"{API}/tenants/{tid}/domains", json={"domain": "shop.farm-example.com"}, headers=owner)
    assert r.status_code == 403 and r.json()["error"]["detail"]["code"] == "feature_not_in_plan"


def test_cancelled_subscription_blocks_new_products(client, db_session_factory):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    set_plan(db_session_factory, tid, "growth", status="cancelled")
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "x", "slug": "x", "price_minor": 1}, headers=h)
    assert r.status_code == 403


def test_only_platform_billing_staff_can_manage_plans(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    body = {"code": "x1", "name": "X", "price_monthly_minor": 1, "price_annual_minor": 1}
    assert client.post(f"{API}/admin/plans", json=body, headers=h).status_code == 403
    assert client.put(f"{API}/admin/tenants/{tid}/plan", json={"plan_code": "scale"}, headers=h).status_code == 403
    assert client.get(f"{API}/tenants/{tid}/subscription", headers=h).json()["plan_code"] == "starter"


def test_unknown_plan_rejected(client, db_session_factory):
    root = make_superadmin(client, db_session_factory)
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    assert client.put(f"{API}/admin/tenants/{tid}/plan", json={"plan_code": "nope"}, headers=root).status_code == 422
