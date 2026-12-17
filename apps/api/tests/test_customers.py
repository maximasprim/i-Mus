"""Customers: created from orders, per shop, notes/tags, spend and segments.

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


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    make_product(client, owner, tid, "tomatoes", status="published")
    publish_tenant(factory, tid)
    return owner, tid


def order(client, slug, phone="0712345678", name="Wanjiru", email=None):
    body = {
        "items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": name, "customer_phone": phone,
        "delivery": {"method": "pickup"}, **({"customer_email": email} if email else {}),
    }
    r = client.post(f"{API}/storefront/checkout", json=body, headers=host(slug))
    assert r.status_code == 201, r.text
    return r.json()


def customers(client, owner, tid, **params):
    r = client.get(f"{API}/tenants/{tid}/customers", params=params, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


def force_status(factory, tid, number, status):
    from sqlalchemy import select

    from app.orders.models import Order

    with factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == __import__("uuid").UUID(tid), Order.number == number))
        o.status = status
        db.commit()


def test_first_order_creates_customer(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm", email="w@example.com")
    body = customers(client, owner, tid)
    assert body["total"] == 1
    c = body["items"][0]
    assert c["phone"] == "254712345678" and c["name"] == "Wanjiru" and c["email"] == "w@example.com"
    assert c["orders"] == 0 and c["segment"] == "prospect"  # unpaid orders are not spend


def test_same_phone_reuses_customer_and_keeps_staff_edits(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm", name="Wanjiru")
    cid = customers(client, owner, tid)["items"][0]["id"]
    client.patch(f"{API}/tenants/{tid}/customers/{cid}", json={"name": "Wanjiru Kamau"}, headers=owner)
    order(client, "farm", phone="0712 345 678", name="W")
    body = customers(client, owner, tid)
    assert body["total"] == 1 and body["items"][0]["name"] == "Wanjiru Kamau"


def test_paid_orders_count_as_spend_and_segment(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    a = order(client, "farm")
    b = order(client, "farm")
    c = order(client, "farm")
    force_status(db_session_factory, tid, a["order_number"], "delivered")
    force_status(db_session_factory, tid, b["order_number"], "paid")
    force_status(db_session_factory, tid, c["order_number"], "cancelled")
    item = customers(client, owner, tid)["items"][0]
    assert item["orders"] == 2 and item["spent_minor"] == 30000 and item["segment"] == "repeat"


def test_profile_lists_orders(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm")
    order(client, "farm")
    cid = customers(client, owner, tid)["items"][0]["id"]
    body = client.get(f"{API}/tenants/{tid}/customers/{cid}", headers=owner).json()
    assert len(body["recent_orders"]) == 2 and body["notes"] == ""


def test_search_by_name_phone_and_email(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm", phone="0712345678", name="Wanjiru", email="w@example.com")
    order(client, "farm", phone="0722000111", name="Otieno")
    assert customers(client, owner, tid, q="otie")["total"] == 1
    assert customers(client, owner, tid, q="0722")["total"] == 1
    assert customers(client, owner, tid, q="W@EXAMPLE")["total"] == 1
    assert customers(client, owner, tid, q="nobody")["total"] == 0


def test_notes_tags_and_opt_in(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm")
    cid = customers(client, owner, tid)["items"][0]["id"]
    r = client.patch(f"{API}/tenants/{tid}/customers/{cid}", json={"notes": " calls after 5pm ", "tags": ["VIP", "vip", "wholesale"], "marketing_opt_in": True}, headers=owner)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["notes"] == "calls after 5pm" and body["tags"] == ["vip", "wholesale"] and body["marketing_opt_in"] is True


def test_checkout_never_opts_in(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm")
    assert customers(client, owner, tid)["items"][0]["marketing_opt_in"] is False


def test_bad_patch_is_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    order(client, "farm")
    cid = customers(client, owner, tid)["items"][0]["id"]
    url = f"{API}/tenants/{tid}/customers/{cid}"
    assert client.patch(url, json={"tags": [str(i) for i in range(11)]}, headers=owner).status_code == 422
    assert client.patch(url, json={"notes": "x" * 2001}, headers=owner).status_code == 422
    assert client.patch(url, json={"email": "not-an-email"}, headers=owner).status_code == 422
    assert client.patch(url, json={"phone": "0700000000"}, headers=owner).status_code == 422  # phone is identity, not editable


def test_customers_are_per_shop(client, db_session_factory):
    owner_a, tid_a = shop(client, db_session_factory, "farm")
    owner_b, tid_b = shop(client, db_session_factory, "dairy")
    order(client, "farm")
    order(client, "dairy")
    cid_a = customers(client, owner_a, tid_a)["items"][0]["id"]
    assert customers(client, owner_b, tid_b)["total"] == 1
    # shop B cannot read or edit shop A's customer, even via its own tenant path
    assert client.get(f"{API}/tenants/{tid_b}/customers/{cid_a}", headers=owner_b).status_code == 404
    assert client.patch(f"{API}/tenants/{tid_b}/customers/{cid_a}", json={"notes": "x"}, headers=owner_b).status_code == 404
    # and cannot use A's tenant path at all
    assert client.get(f"{API}/tenants/{tid_a}/customers", headers=owner_b).status_code == 404


def test_support_can_edit_but_fulfillment_cannot_even_read(client, db_session_factory):
    from app.iam.permissions import has_permission

    assert has_permission("customer_support", "customers:write")
    assert has_permission("sales_manager", "customers:write")
    assert not has_permission("fulfillment_staff", "customers:read")
    assert not has_permission("analyst", "customers:write")
