"""Barcode, brand, old price, cost price and size. Written without a database to run them on."""
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup
from tests.test_orders_inventory import host


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    return owner, tid


def test_details_are_saved_and_shown_but_cost_is_not(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = make_product(client, owner, tid, "tomatoes", price_minor=15000, status="published", compare_at_price_minor=20000, cost_price_minor=9000,
                     barcode="4006381333931", brand=" Acme  Farms ", manufacturer="Acme Ltd", weight_grams=500, length_mm=100, width_mm=200, height_mm=300)
    assert p["barcode"] == "4006381333931" and p["brand"] == "Acme Farms" and p["weight_grams"] == 500 and p["height_mm"] == 300
    assert p["compare_at_price_minor"] == 20000 and p["discount_percent"] == 25
    assert "cost_price_minor" not in p
    publish_tenant(db_session_factory, tid)
    pub = client.get(f"{API}/storefront/products/tomatoes", headers=host("farm"))
    assert pub.status_code == 200 and "cost" not in pub.text and "9000" not in pub.text
    listing = client.get(f"{API}/storefront/products", headers=host("farm"))
    assert "cost_price" not in listing.text
    staff_list = client.get(f"{API}/tenants/{tid}/products", headers=owner)
    assert "cost_price" not in staff_list.text


def test_pricing_endpoint_and_margins(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = make_product(client, owner, tid, "tomatoes", price_minor=10000, cost_price_minor=6000, status="published")
    make_product(client, owner, tid, "nocost", price_minor=5000, status="published")
    d = client.get(f"{API}/tenants/{tid}/products/{p['id']}/pricing", headers=owner).json()
    assert d["cost_price_minor"] == 6000 and d["margin_minor"] == 4000 and d["margin_percent"] == 40.0
    m = client.get(f"{API}/tenants/{tid}/margins", headers=owner).json()
    assert [r["slug"] for r in m["products"]] == ["tomatoes"] and m["without_cost"] == 1


def test_cost_price_needs_edit_rights(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = make_product(client, owner, tid, "tomatoes", cost_price_minor=100)
    outsider = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}/products/{p['id']}/pricing", headers=outsider).status_code in (403, 404)
    assert client.get(f"{API}/tenants/{tid}/margins", headers=outsider).status_code in (403, 404)


def test_bad_details_are_422(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    base = {"name": "X", "slug": "x", "price_minor": 1000}
    bad = [
        {"barcode": "4006381333932"}, {"barcode": "has space"}, {"compare_at_price_minor": 1000}, {"compare_at_price_minor": 500},
        {"weight_grams": 0}, {"length_mm": 100}, {"length_mm": 100, "width_mm": 0, "height_mm": 5}, {"cost_price_minor": -1},
    ]
    for extra in bad:
        r = client.post(f"{API}/tenants/{tid}/products", json={**base, **extra}, headers=owner)
        assert r.status_code == 422, (extra, r.text)


def test_barcode_is_unique_per_shop_only(client, db_session_factory):
    owner, tid = shop(client, db_session_factory, "farm")
    owner2, tid2 = shop(client, db_session_factory, "shoes")
    make_product(client, owner, tid, "a", barcode="abc-123")
    r = client.post(f"{API}/tenants/{tid}/products", json={"name": "B", "slug": "b", "price_minor": 100, "barcode": "ABC-123"}, headers=owner)
    assert r.status_code == 409
    assert make_product(client, owner2, tid2, "a", barcode="ABC-123")["barcode"] == "ABC-123"
    # two products without a barcode are fine
    make_product(client, owner, tid, "c")
    make_product(client, owner, tid, "d")


def test_patch_rules_use_the_new_price_and_can_clear(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = make_product(client, owner, tid, "tomatoes", price_minor=10000, compare_at_price_minor=12000)
    url = f"{API}/tenants/{tid}/products/{p['id']}"
    assert client.patch(url, json={"price_minor": 13000}, headers=owner).status_code == 422  # price would pass the old price
    assert client.patch(url, json={"price_minor": 13000, "compare_at_price_minor": None}, headers=owner).status_code == 200
    r = client.patch(url, json={"brand": "  ", "barcode": ""}, headers=owner).json()
    assert r["brand"] is None and r["barcode"] is None and r["compare_at_price_minor"] is None


def test_search_finds_brand_and_barcode(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    make_product(client, owner, tid, "tomatoes", status="published", brand="Kilimo", barcode="ZX-9911")
    make_product(client, owner, tid, "onions", status="published")
    publish_tenant(db_session_factory, tid)
    for q in ("kilimo", "zx-9911"):
        items = client.get(f"{API}/storefront/products", params={"q": q}, headers=host("farm")).json()["items"]
        assert [i["slug"] for i in items] == ["tomatoes"], q
