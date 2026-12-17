"""Product variants: options, own price, own stock, checkout and the order snapshot.

Written without being able to run them (see docs/status.md).
"""
import pytest

from app.core.ratelimit import limiter
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def shop(client, factory, slug="tees"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    product = make_product(client, owner, tid, "tshirt", status="published")  # base price 15000
    publish_tenant(factory, tid)
    return owner, tid, product


def add_variant(client, owner, tid, pid, options, **extra):
    return client.post(f"{API}/tenants/{tid}/products/{pid}/variants", json={"options": options, **extra}, headers=owner)


def stock(client, owner, tid, pid, vid, delta):
    r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": pid, "variant_id": vid, "delta": delta}, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


def buy(client, slug, options, qty=1, product="tshirt"):
    item = {"product_slug": product, "quantity": qty}
    if options is not None:
        item["options"] = options
    return client.post(
        f"{API}/storefront/checkout",
        json={"items": [item], "customer_name": "Wanjiru", "customer_phone": "0712345678", "delivery": {"method": "pickup"}},
        headers=host(slug),
    )


# ---------- managing variants ----------

def test_create_and_list(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    r = add_variant(client, owner, tid, p["id"], {"Size": "M", "Colour": "Red"}, sku="TS-M-R", price_minor=17500)
    assert r.status_code == 201, r.text
    assert r.json()["label"] == "M / Red"
    assert r.json()["price_minor"] == 17500
    r = add_variant(client, owner, tid, p["id"], {"Size": "L", "Colour": "Red"})
    assert r.json()["price_minor"] == 15000  # falls back to the product price
    items = client.get(f"{API}/tenants/{tid}/products/{p['id']}/variants", headers=owner).json()["items"]
    assert len(items) == 2


def test_duplicate_combination_refused_ignoring_case_and_order(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    assert add_variant(client, owner, tid, p["id"], {"Size": "M", "Colour": "Red"}).status_code == 201
    assert add_variant(client, owner, tid, p["id"], {"colour": "RED", "size": "m"}).status_code == 409


def test_option_names_must_match_across_variants(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    add_variant(client, owner, tid, p["id"], {"Size": "M"})
    assert add_variant(client, owner, tid, p["id"], {"Colour": "Red"}).status_code == 422


def test_bad_input_is_refused(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    assert add_variant(client, owner, tid, p["id"], {}).status_code == 422
    assert add_variant(client, owner, tid, p["id"], {"Size": "M"}, price_minor=-5).status_code == 422


def test_other_shop_cannot_touch_variants(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    add_variant(client, owner, tid, p["id"], {"Size": "M"})
    other = signup(client, "other@example.com")
    make_tenant(client, other, "rival")
    assert client.get(f"{API}/tenants/{tid}/products/{p['id']}/variants", headers=other).status_code == 404


def test_patch_price_and_clear_it(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    v = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    url = f"{API}/tenants/{tid}/products/{p['id']}/variants/{v['id']}"
    assert client.patch(url, json={"price_minor": 9000}, headers=owner).json()["price_minor"] == 9000
    assert client.patch(url, json={"clear_price": True}, headers=owner).json()["price_minor"] == 15000


def test_delete_unused_variant_but_not_one_with_history(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    a = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    b = add_variant(client, owner, tid, p["id"], {"Size": "L"}).json()
    stock(client, owner, tid, p["id"], b["id"], 3)
    base = f"{API}/tenants/{tid}/products/{p['id']}/variants"
    assert client.delete(f"{base}/{a['id']}", headers=owner).status_code == 204
    assert client.delete(f"{base}/{b['id']}", headers=owner).status_code == 409


# ---------- stock per variant ----------

def test_stock_is_kept_per_variant(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    m = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    l = add_variant(client, owner, tid, p["id"], {"Size": "L"}).json()
    stock(client, owner, tid, p["id"], m["id"], 2)
    stock(client, owner, tid, p["id"], l["id"], 7)
    items = {i["id"]: i for i in client.get(f"{API}/tenants/{tid}/products/{p['id']}/variants", headers=owner).json()["items"]}
    assert items[m["id"]]["available"] == 2
    assert items[l["id"]]["available"] == 7


def test_adjusting_a_product_with_variants_needs_a_variant(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    add_variant(client, owner, tid, p["id"], {"Size": "M"})
    r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "delta": 5}, headers=owner)
    assert r.status_code == 422


def test_adjusting_with_a_foreign_variant_is_404(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    other_p = make_product(client, owner, tid, "hoodie", status="published")
    v = add_variant(client, owner, tid, other_p["id"], {"Size": "M"}).json()
    r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "variant_id": v["id"], "delta": 1}, headers=owner)
    assert r.status_code == 404


# ---------- storefront ----------

def test_storefront_shows_active_variants_and_matrix(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    add_variant(client, owner, tid, p["id"], {"Size": "M", "Colour": "Red"})
    hidden = add_variant(client, owner, tid, p["id"], {"Size": "S", "Colour": "Blue"}).json()
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}/variants/{hidden['id']}", json={"is_active": False}, headers=owner)
    body = client.get(f"{API}/storefront/products/tshirt", headers=host("tees")).json()
    assert [v["label"] for v in body["variants"]] == ["M / Red"]
    assert body["option_matrix"] == {"Size": ["M"], "Colour": ["Red"]}


# ---------- checkout ----------

def test_checkout_uses_variant_price_and_snapshots_it(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    v = add_variant(client, owner, tid, p["id"], {"Size": "M", "Colour": "Red"}, price_minor=17500, sku="TS-M-R").json()
    stock(client, owner, tid, p["id"], v["id"], 5)
    r = buy(client, "tees", {"size": "m", "colour": "red"}, qty=2)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["subtotal_minor"] == 35000
    line = body["items"][0]
    assert line["variant_label"] == "M / Red" and line["sku"] == "TS-M-R" and line["unit_price_minor"] == 17500
    # later edits do not change what was ordered
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}/variants/{v['id']}", json={"price_minor": 99999}, headers=owner)
    tracked = client.get(f"{API}/storefront/orders/{body['order_number']}", headers={**host("tees"), "X-Order-Token": body["tracking_token"]}).json()
    assert tracked["items"][0]["unit_price_minor"] == 17500


def test_must_choose_an_option_when_product_has_variants(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    add_variant(client, owner, tid, p["id"], {"Size": "M"})
    r = buy(client, "tees", None)
    assert r.status_code == 422 and r.json()["error"]["detail"]["code"] == "choose_option"
    assert buy(client, "tees", {"Size": "XXL"}).status_code == 422


def test_options_for_a_plain_product_are_refused(client, db_session_factory):
    shop(client, db_session_factory)
    r = buy(client, "tees", {"Size": "M"})
    assert r.status_code == 422 and r.json()["error"]["detail"]["code"] == "no_such_option"


def test_inactive_variant_cannot_be_bought(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    a = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    add_variant(client, owner, tid, p["id"], {"Size": "L"})
    client.patch(f"{API}/tenants/{tid}/products/{p['id']}/variants/{a['id']}", json={"is_active": False}, headers=owner)
    assert buy(client, "tees", {"Size": "M"}).status_code == 422


def test_out_of_stock_is_per_variant(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    m = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    l = add_variant(client, owner, tid, p["id"], {"Size": "L"}).json()
    stock(client, owner, tid, p["id"], m["id"], 1)
    stock(client, owner, tid, p["id"], l["id"], 10)
    assert buy(client, "tees", {"Size": "M"}).status_code == 201
    r = buy(client, "tees", {"Size": "M"})
    assert r.status_code == 409 and r.json()["error"]["detail"]["code"] == "out_of_stock"
    assert "M" in r.json()["error"]["detail"]["message"]
    assert buy(client, "tees", {"Size": "L"}, qty=4).status_code == 201  # large stock untouched by medium's sell-out


def test_cancelling_releases_only_that_variants_stock(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    m = add_variant(client, owner, tid, p["id"], {"Size": "M"}).json()
    l = add_variant(client, owner, tid, p["id"], {"Size": "L"}).json()
    stock(client, owner, tid, p["id"], m["id"], 3)
    stock(client, owner, tid, p["id"], l["id"], 3)
    order = buy(client, "tees", {"Size": "M"}, qty=3).json()
    assert buy(client, "tees", {"Size": "M"}).status_code == 409
    orders = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"]
    oid = next(o["id"] for o in orders if o["number"] == order["order_number"])
    r = client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner)
    assert r.status_code == 200, r.text
    items = {i["id"]: i for i in client.get(f"{API}/tenants/{tid}/products/{p['id']}/variants", headers=owner).json()["items"]}
    assert items[m["id"]]["available"] == 3 and items[l["id"]]["available"] == 3


def test_same_product_different_choices_become_separate_lines(client, db_session_factory):
    owner, tid, p = shop(client, db_session_factory)
    m = add_variant(client, owner, tid, p["id"], {"Size": "M"}, price_minor=10000).json()
    l = add_variant(client, owner, tid, p["id"], {"Size": "L"}, price_minor=12000).json()
    stock(client, owner, tid, p["id"], m["id"], 5)
    stock(client, owner, tid, p["id"], l["id"], 5)
    r = client.post(
        f"{API}/storefront/checkout",
        json={"items": [
            {"product_slug": "tshirt", "quantity": 1, "options": {"Size": "M"}},
            {"product_slug": "tshirt", "quantity": 2, "options": {"Size": "L"}},
            {"product_slug": "tshirt", "quantity": 1, "options": {"size": "m"}},
        ], "customer_name": "W", "customer_phone": "0712345678", "delivery": {"method": "pickup"}},
        headers=host("tees"),
    )
    assert r.status_code == 201, r.text
    assert r.json()["subtotal_minor"] == 2 * 10000 + 2 * 12000
    assert len(r.json()["items"]) == 2
