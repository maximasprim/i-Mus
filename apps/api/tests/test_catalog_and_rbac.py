from datetime import datetime, timezone

from app.iam.models import User
from app.tenancy.models import TenantDomain
from tests.conftest import API, make_product, make_tenant, publish_tenant, set_plan, signup


def test_register_login_me_and_duplicate(client):
    headers = signup(client, "Person@Example.com", "Person")
    assert client.get(f"{API}/auth/me", headers=headers).json()["email"] == "person@example.com"
    r = client.post(f"{API}/auth/register", json={"email": "person@example.com", "password": "correct-horse-battery", "full_name": "x"})
    assert r.status_code == 409
    r = client.post(f"{API}/auth/login", json={"email": "person@example.com", "password": "wrong-password"})
    assert r.status_code == 401


def test_weak_password_rejected_without_echoing_it(client):
    r = client.post(f"{API}/auth/register", json={"email": "a@example.com", "password": "short", "full_name": "x"})
    assert r.status_code == 422
    assert '"short"' not in r.text  # submitted value is never echoed back


def test_tenant_slug_rules(client):
    h = signup(client, "o@example.com")
    for bad in ("Admin", "www", "a", "has space", "-lead"):
        assert client.post(f"{API}/tenants", json={"name": "N", "slug": bad}, headers=h).status_code == 422
    make_tenant(client, h, "good-slug")
    assert client.post(f"{API}/tenants", json={"name": "N2", "slug": "good-slug"}, headers=h).status_code == 409


def test_read_only_role_cannot_write(client, db_session_factory):
    owner = signup(client, "owner@example.com")
    analyst = signup(client, "analyst@example.com")
    tid = make_tenant(client, owner, "farm")
    set_plan(db_session_factory, tid, "growth")  # starter allows only one staff account
    make_product(client, owner, tid)

    r = client.post(f"{API}/tenants/{tid}/members", json={"email": "analyst@example.com", "role_key": "analyst"}, headers=owner)
    assert r.status_code == 201

    assert client.get(f"{API}/tenants/{tid}/products", headers=analyst).status_code == 200
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "x", "slug": "x", "price_minor": 1}, headers=analyst)
    assert r.status_code == 403
    assert client.post(f"{API}/tenants/{tid}/members", json={"email": "owner@example.com", "role_key": "analyst"}, headers=analyst).status_code == 403


def test_custom_attributes_agriculture_and_footwear_use_same_schema(client):
    farm = signup(client, "farm@example.com")
    shoes = signup(client, "shoes@example.com")
    farm_id = make_tenant(client, farm, "farm")
    shoe_id = make_tenant(client, shoes, "shoes")

    def attr(h, tid, **body):
        r = client.post(f"{API}/tenants/{tid}/attributes", json=body, headers=h)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def category(h, tid, slug):
        r = client.post(f"{API}/tenants/{tid}/categories", json={"name": slug, "slug": slug}, headers=h)
        return r.json()["id"]

    def attach(h, tid, cid, aid):
        assert client.post(f"{API}/tenants/{tid}/categories/{cid}/attributes", json={"attribute_id": aid}, headers=h).status_code == 201

    veg = category(farm, farm_id, "vegetables")
    attach(farm, farm_id, veg, attr(farm, farm_id, code="grade", label="Grade", data_type="select", options=["A", "B"], is_required=True))
    attach(farm, farm_id, veg, attr(farm, farm_id, code="harvest_date", label="Harvest date", data_type="date"))
    attach(farm, farm_id, veg, attr(farm, farm_id, code="organic", label="Organic", data_type="boolean"))

    run = category(shoes, shoe_id, "running")
    attach(shoes, shoe_id, run, attr(shoes, shoe_id, code="size", label="Size", data_type="number", is_required=True))
    attach(shoes, shoe_id, run, attr(shoes, shoe_id, code="material", label="Material", data_type="text"))

    r = client.post(
        f"{API}/tenants/{farm_id}/products",
        json={"name": "Tomatoes", "slug": "tomatoes", "price_minor": 12000, "category_id": veg, "status": "published",
              "attributes": {"grade": "A", "harvest_date": "2026-10-01", "organic": True}},
        headers=farm,
    )
    assert r.status_code == 201, r.text
    assert r.json()["attributes"] == {"grade": "A", "harvest_date": "2026-10-01", "organic": True}

    r = client.post(
        f"{API}/tenants/{shoe_id}/products",
        json={"name": "Trainer", "slug": "trainer", "price_minor": 499900, "category_id": run, "status": "published",
              "attributes": {"size": 42, "material": "mesh"}},
        headers=shoes,
    )
    assert r.status_code == 201, r.text
    assert r.json()["attributes"] == {"size": 42.0, "material": "mesh"}


def test_attribute_validation(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    cid = client.post(f"{API}/tenants/{tid}/categories", json={"name": "Veg", "slug": "veg"}, headers=h).json()["id"]
    aid = client.post(
        f"{API}/tenants/{tid}/attributes",
        json={"code": "grade", "label": "Grade", "data_type": "select", "options": ["A", "B"], "is_required": True},
        headers=h,
    ).json()["id"]
    client.post(f"{API}/tenants/{tid}/categories/{cid}/attributes", json={"attribute_id": aid}, headers=h)

    base = {"name": "T", "slug": "t", "price_minor": 100, "category_id": cid}
    # invalid option
    assert client.post(f"{API}/tenants/{tid}/products", json={**base, "attributes": {"grade": "Z"}}, headers=h).status_code == 422
    # unknown attribute for this category
    assert client.post(f"{API}/tenants/{tid}/products", json={**base, "attributes": {"nope": 1}}, headers=h).status_code == 422
    # drafts may omit required attributes, publishing may not
    assert client.post(f"{API}/tenants/{tid}/products", json=base, headers=h).status_code == 201
    r = client.patch(f"{API}/tenants/{tid}/products/{client.get(f'{API}/tenants/{tid}/products', headers=h).json()['items'][0]['id']}",
                     json={"status": "published"}, headers=h)
    assert r.status_code == 422
    # negative price rejected
    assert client.post(f"{API}/tenants/{tid}/products", json={**base, "slug": "n", "price_minor": -5}, headers=h).status_code == 422


def test_product_list_filter_pagination_and_archive(client):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    for i in range(5):
        make_product(client, h, tid, slug=f"item-{i}", status="published" if i % 2 == 0 else "draft")
    page = client.get(f"{API}/tenants/{tid}/products?limit=2&offset=0", headers=h).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    assert client.get(f"{API}/tenants/{tid}/products?status=published", headers=h).json()["total"] == 3
    pid = page["items"][0]["id"]
    assert client.delete(f"{API}/tenants/{tid}/products/{pid}", headers=h).status_code == 204
    assert client.get(f"{API}/tenants/{tid}/products/{pid}", headers=h).json()["status"] == "archived"


def test_unverified_custom_domain_does_not_resolve_until_verified(client, db_session_factory):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    set_plan(db_session_factory, tid, "growth")  # custom domains are a paid feature
    publish_tenant(db_session_factory, tid)
    make_product(client, h, tid, slug="tomatoes", status="published")

    r = client.post(f"{API}/tenants/{tid}/domains", json={"domain": "Shop.Farm-Example.com"}, headers=h)
    assert r.status_code == 201 and r.json()["verified"] is False
    assert client.post(f"{API}/tenants/{tid}/domains", json={"domain": "shop.farm-example.com"}, headers=h).status_code == 409

    host = {"X-Storefront-Host": "shop.farm-example.com"}
    assert client.get(f"{API}/storefront/products", headers=host).status_code == 404

    with db_session_factory() as db:
        d = db.query(TenantDomain).one()
        d.verified_at = datetime.now(timezone.utc)
        db.commit()
    assert client.get(f"{API}/storefront/products", headers=host).status_code == 200


def test_subdomain_rules(client, db_session_factory):
    h = signup(client, "o@example.com")
    tid = make_tenant(client, h, "farm")
    publish_tenant(db_session_factory, tid)
    make_product(client, h, tid, slug="t", status="published")
    ok = client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm.shop.test:3000"})
    assert ok.status_code == 200
    for bad in ("evil.farm.shop.test", "other.shop.test", "farm.shop.test.evil.com", "www.shop.test"):
        assert client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": bad}).status_code == 404


def test_superadmin_suspension_blocks_staff_and_storefront(client, db_session_factory):
    owner = signup(client, "owner@example.com")
    admin = signup(client, "root@example.com")
    tid = make_tenant(client, owner, "farm")
    publish_tenant(db_session_factory, tid)
    make_product(client, owner, tid, slug="t", status="published")

    # ordinary users cannot use admin routes
    assert client.patch(f"{API}/admin/tenants/{tid}/status", json={"status": "suspended"}, headers=owner).status_code == 403

    with db_session_factory() as db:
        db.query(User).filter(User.email == "root@example.com").one().platform_role = "superadmin"
        db.commit()

    assert client.patch(f"{API}/admin/tenants/{tid}/status", json={"status": "suspended"}, headers=admin).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/products", headers=owner).status_code == 403
    assert client.get(f"{API}/storefront/products", headers={"X-Storefront-Host": "farm.shop.test"}).status_code == 404

    client.patch(f"{API}/admin/tenants/{tid}/status", json={"status": "active"}, headers=admin)
    assert client.get(f"{API}/tenants/{tid}/products", headers=owner).status_code == 200


def test_responses_carry_request_id_and_security_headers(client):
    r = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["error"]["request_id"]
