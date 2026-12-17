from app.scripts.seed_demo import seed_demo
from tests.conftest import API, make_tenant, signup


def test_category_attributes_endpoint_lists_only_that_categorys_attributes(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    veg = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Veg", "slug": "veg"}, headers=h).json()["id"]
    fruit = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Fruit", "slug": "fruit"}, headers=h).json()["id"]
    for code in ("grade", "variety"):
        a = client.post(f"{API}/tenants/{tid}/attributes", json={"code": code, "label": code, "data_type": "text"}, headers=h).json()["id"]
        client.post(f"{API}/tenants/{tid}/categories/{veg}/attributes", json={"attribute_id": a}, headers=h)

    assert [a["code"] for a in client.get(f"{API}/tenants/{tid}/categories/{veg}/attributes", headers=h).json()] == ["grade", "variety"]
    assert client.get(f"{API}/tenants/{tid}/categories/{fruit}/attributes", headers=h).json() == []


def test_category_attributes_endpoint_is_tenant_scoped(client):
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    a_id = make_tenant(client, a, "farm-a")
    b_id = make_tenant(client, b, "shoes-b")
    cat = client.post(f"{API}/tenants/{a_id}/categories", json={"name": "Veg", "slug": "veg"}, headers=a).json()["id"]
    assert client.get(f"{API}/tenants/{a_id}/categories/{cat}/attributes", headers=b).status_code == 404
    assert client.get(f"{API}/tenants/{b_id}/categories/{cat}/attributes", headers=b).status_code == 404


def test_demo_seed_creates_three_industries_on_one_schema_and_is_idempotent(client, db_session_factory):
    with db_session_factory() as db:
        assert seed_demo(db, "demo-password-123") == ["farm-demo", "shoes-demo", "tech-demo"]
    with db_session_factory() as db:
        assert seed_demo(db, "demo-password-123") == []

    def login(email):
        r = client.post(f"{API}/auth/login", json={"email": email, "password": "demo-password-123"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    codes = {}
    for slug, email in (("farm-demo", "owner@farm-demo.example"), ("shoes-demo", "owner@shoes-demo.example"), ("tech-demo", "owner@tech-demo.example")):
        h = login(email)
        tid = client.get(f"{API}/tenants", headers=h).json()[0]["id"]
        codes[slug] = {a["code"] for a in client.get(f"{API}/tenants/{tid}/attributes", headers=h).json()}
        shop = client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": f"{slug}.shop.test"}).json()
        assert shop["total"] == 2
        assert all(p["attributes"] for p in shop["items"])

    assert "harvest_date" in codes["farm-demo"] and "harvest_date" not in codes["shoes-demo"]
    assert "size" in codes["shoes-demo"] and "ram_gb" in codes["tech-demo"] and "ram_gb" not in codes["farm-demo"]
    farm = client.get(f"{API}/storefront/products/roma-tomatoes", headers={"X-Storefront-Host": "farm-demo.shop.test"}).json()
    assert farm["attributes"]["grade"] == "A" and farm["attributes"]["organic"] is True and farm["attributes"]["harvest_date"] == "2026-10-10"
