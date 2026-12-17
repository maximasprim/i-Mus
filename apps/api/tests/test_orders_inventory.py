"""Inventory, checkout and the order lifecycle.

Written without being able to run them (see docs/status.md). SQLite cannot reproduce real concurrent
writers, so the "last unit" case is tested sequentially; a Postgres concurrency test is still owed.
"""
import uuid
from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.core.ratelimit import FixedWindowLimiter, limiter
from app.orders import service as order_service
from app.orders.models import Order
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def set_settings(factory, tenant_id: str, **values) -> None:
    from app.tenancy.models import Tenant

    with factory() as db:
        t = db.get(Tenant, uuid.UUID(tenant_id))
        t.settings = {**(t.settings or {}), **values}
        db.commit()


def store(client, factory, slug="farm", stock: int | None = 5, **settings):
    """A published store with one product, optionally stocked. Returns (owner_headers, tenant_id, product)."""
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    product = make_product(client, owner, tid, "tomatoes", status="published")
    publish_tenant(factory, tid)
    if settings:
        set_settings(factory, tid, **settings)
    if stock is not None:
        r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": product["id"], "delta": stock}, headers=owner)
        assert r.status_code == 200, r.text
    return owner, tid, product


def checkout(client, slug="farm", qty=1, phone="0712345678", delivery=None, **extra):
    body = {
        "items": [{"product_slug": "tomatoes", "quantity": qty}],
        "customer_name": "Wanjiru", "customer_phone": phone, "delivery": delivery or {"method": "pickup"}, **extra,
    }
    return client.post(f"{API}/storefront/checkout", json=body, headers=host(slug))


# ---------- pricing is the server's job ----------

def test_totals_are_computed_on_the_server(client, db_session_factory):
    store(client, db_session_factory, tax_rate_bps=1600, delivery_fee_minor=20000)
    r = checkout(client, qty=2, delivery={"method": "delivery", "county": "Nairobi", "address_line": "Moi Ave 1"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["subtotal_minor"] == 30000  # 2 x 15000
    assert body["tax_minor"] == 4800  # 16%
    assert body["delivery_fee_minor"] == 20000
    assert body["total_minor"] == 54800
    assert body["status"] == "pending_payment"
    assert body["tracking_token"]


def test_pickup_has_no_delivery_fee(client, db_session_factory):
    store(client, db_session_factory, delivery_fee_minor=20000)
    assert checkout(client).json()["delivery_fee_minor"] == 0


def test_client_supplied_prices_are_rejected(client, db_session_factory):
    store(client, db_session_factory)
    body = {
        "items": [{"product_slug": "tomatoes", "quantity": 1, "unit_price_minor": 1}],
        "customer_name": "X", "customer_phone": "0712345678", "delivery": {"method": "pickup"},
    }
    assert client.post(f"{API}/storefront/checkout", json=body, headers=host("farm")).status_code == 422
    body["items"] = [{"product_slug": "tomatoes", "quantity": 1}]
    body["total_minor"] = 1
    assert client.post(f"{API}/storefront/checkout", json=body, headers=host("farm")).status_code == 422


def test_delivery_needs_an_address(client, db_session_factory):
    store(client, db_session_factory)
    assert checkout(client, delivery={"method": "delivery"}).status_code == 422


def test_bad_phone_is_rejected(client, db_session_factory):
    store(client, db_session_factory)
    assert checkout(client, phone="12345").status_code == 422


def test_unpublished_store_cannot_take_orders(client, db_session_factory):
    owner = signup(client, "o@example.com")
    tid = make_tenant(client, owner, "hidden")
    make_product(client, owner, tid, "tomatoes", status="published")
    assert checkout(client, slug="hidden").status_code == 404


def test_unknown_product_is_rejected(client, db_session_factory):
    store(client, db_session_factory)
    body = {"items": [{"product_slug": "nope", "quantity": 1}], "customer_name": "X", "customer_phone": "0712345678", "delivery": {"method": "pickup"}}
    assert client.post(f"{API}/storefront/checkout", json=body, headers=host("farm")).status_code == 422


def test_order_numbers_count_up_per_tenant(client, db_session_factory):
    store(client, db_session_factory, slug="farm", stock=None)
    store(client, db_session_factory, slug="shoes", stock=None)
    a1 = checkout(client, "farm").json()["order_number"]
    a2 = checkout(client, "farm", phone="0722000000").json()["order_number"]
    b1 = checkout(client, "shoes").json()["order_number"]
    assert (a1, a2, b1) == (1, 2, 1)


# ---------- stock ----------

def test_checkout_reserves_stock(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=5)
    assert checkout(client, qty=2).status_code == 201
    inv = client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]
    assert (inv["on_hand"], inv["reserved"], inv["available"]) == (5, 2, 3)


def test_last_unit_cannot_be_sold_twice(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=1)
    assert checkout(client, phone="0711111111").status_code == 201
    r = checkout(client, phone="0722222222")
    assert r.status_code == 409
    detail = r.json()["error"]["detail"]
    assert detail["code"] == "out_of_stock" and detail["available"] == 0
    # the failed attempt left nothing behind
    inv = client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]
    assert inv["reserved"] == 1
    assert client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["total"] == 1


def test_untracked_product_is_not_limited(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    assert checkout(client, qty=500).status_code == 201


def test_cannot_remove_stock_that_is_reserved(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=5)
    checkout(client, qty=4)
    r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": product["id"], "delta": -2}, headers=owner)
    assert r.status_code == 409
    ok = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": product["id"], "delta": -1}, headers=owner)
    assert ok.status_code == 200 and ok.json()["available"] == 0


def test_zero_adjustment_is_rejected(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=None)
    r = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": product["id"], "delta": 0}, headers=owner)
    assert r.status_code == 422


def test_movements_are_recorded(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=5)
    items = client.get(f"{API}/tenants/{tid}/inventory/movements", headers=owner).json()["items"]
    assert [(m["kind"], m["delta"]) for m in items] == [("adjustment", 5)]


# ---------- lifecycle ----------

def first_order(client, owner, tid) -> dict:
    return client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]


def test_cancel_releases_stock(client, db_session_factory):
    owner, tid, product = store(client, db_session_factory, stock=1)
    checkout(client)
    oid = first_order(client, owner, tid)["id"]
    r = client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["available"] == 1
    assert checkout(client, phone="0733333333").status_code == 201  # the unit can be sold again


def test_staff_cannot_mark_an_order_paid_or_refunded(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    oid = first_order(client, owner, tid)["id"]
    for target in ("paid", "payment_processing", "refunded"):
        r = client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": target}, headers=owner)
        assert r.status_code == 422, target
    assert first_order(client, owner, tid)["status"] == "pending_payment"


def test_invalid_and_unknown_transitions_are_rejected(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    oid = first_order(client, owner, tid)["id"]
    assert client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "delivered"}, headers=owner).status_code == 422
    assert client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "teleported"}, headers=owner).status_code == 422


def test_cancelled_is_final(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    oid = first_order(client, owner, tid)["id"]
    client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner)
    assert client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "pending_payment"}, headers=owner).status_code == 422


def test_dispatch_consumes_stock(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=5)
    checkout(client, qty=2)
    oid = first_order(client, owner, tid)["id"]
    with db_session_factory() as db:  # payment is not built yet, so put the order where payment would have
        db.get(Order, uuid.UUID(oid)).status = "ready_for_dispatch"
        db.commit()
    r = client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "dispatched"}, headers=owner)
    assert r.status_code == 200, r.text
    inv = client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]
    assert (inv["on_hand"], inv["reserved"]) == (3, 0)
    kinds = [m["kind"] for m in client.get(f"{API}/tenants/{tid}/inventory/movements", headers=owner).json()["items"]]
    assert "sale" in kinds


def test_history_records_each_change(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    oid = first_order(client, owner, tid)["id"]
    client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled", "note": "customer called"}, headers=owner)
    detail = client.get(f"{API}/tenants/{tid}/orders/{oid}", headers=owner).json()
    assert [(h["from"], h["to"]) for h in detail["history"]] == [(None, "pending_payment"), ("pending_payment", "cancelled")]


def test_expired_unpaid_orders_are_cancelled_and_release_stock(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=2)
    checkout(client, qty=2)
    with db_session_factory() as db:
        n = order_service.expire_unpaid_orders(db, older_than=timedelta(hours=1), now=utcnow() + timedelta(hours=2))
        db.commit()
    assert n == 1
    assert first_order(client, owner, tid)["status"] == "cancelled"
    assert client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["available"] == 2


def test_recent_unpaid_orders_are_not_expired(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    checkout(client)
    with db_session_factory() as db:
        assert order_service.expire_unpaid_orders(db, older_than=timedelta(hours=1)) == 0


# ---------- abuse limits ----------

def test_pending_orders_per_phone_are_capped(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    for _ in range(3):
        assert checkout(client).status_code == 201
    assert checkout(client).status_code == 429
    assert checkout(client, phone="0799999999").status_code == 201  # a different shopper is unaffected


def test_checkout_is_rate_limited_per_client(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    codes = [checkout(client, phone=f"07000000{i:02d}").status_code for i in range(12)]
    assert 429 in codes


def test_limiter_window():
    lim = FixedWindowLimiter()
    assert [lim.allow("k", 2, 60, now=0) for _ in range(3)] == [True, True, False]
    assert lim.allow("other", 2, 60, now=0)  # keys are independent
    assert lim.allow("k", 2, 60, now=61)  # a new window starts


# ---------- tracking ----------

def test_tracking_needs_the_token(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    placed = checkout(client).json()
    n, token = placed["order_number"], placed["tracking_token"]
    ok = client.get(f"{API}/storefront/orders/{n}", headers={**host("farm"), "X-Order-Token": token})
    assert ok.status_code == 200 and ok.json()["order_number"] == n
    assert "tracking_token" not in ok.json()
    wrong = client.get(f"{API}/storefront/orders/{n}", headers={**host("farm"), "X-Order-Token": "wrong"})
    none = client.get(f"{API}/storefront/orders/{n}", headers=host("farm"))
    missing = client.get(f"{API}/storefront/orders/999", headers={**host("farm"), "X-Order-Token": token})
    assert wrong.status_code == none.status_code == missing.status_code == 404
    # cannot tell "wrong token" from "no such order" (the request id differs on every response, so compare the rest)
    assert wrong.json()["error"]["detail"] == missing.json()["error"]["detail"] and wrong.json()["error"]["status"] == missing.json()["error"]["status"]


def test_token_is_stored_only_as_a_hash(client, db_session_factory):
    store(client, db_session_factory, stock=None)
    token = checkout(client).json()["tracking_token"]
    with db_session_factory() as db:
        stored = db.query(Order).one().tracking_token_hash
    assert stored != token and token not in stored


def test_token_from_one_store_does_not_open_another_stores_order(client, db_session_factory):
    store(client, db_session_factory, slug="farm", stock=None)
    store(client, db_session_factory, slug="shoes", stock=None)
    token = checkout(client, "farm").json()["tracking_token"]
    r = client.get(f"{API}/storefront/orders/1", headers={**host("shoes"), "X-Order-Token": token})
    assert r.status_code == 404


# ---------- tenant isolation and permissions ----------

def test_other_tenants_cannot_see_orders_or_stock(client, db_session_factory):
    owner_a, tid_a, product_a = store(client, db_session_factory, slug="farm", stock=3)
    checkout(client, "farm")
    oid = first_order(client, owner_a, tid_a)["id"]

    owner_b = signup(client, "b@example.com")
    tid_b = make_tenant(client, owner_b, "shoes")

    # not a member of A: the tenant itself is invisible
    assert client.get(f"{API}/tenants/{tid_a}/orders", headers=owner_b).status_code == 404
    assert client.get(f"{API}/tenants/{tid_a}/inventory", headers=owner_b).status_code == 404
    assert client.post(f"{API}/tenants/{tid_a}/inventory/adjust", json={"product_id": product_a["id"], "delta": 1}, headers=owner_b).status_code == 404
    # member of B asking for A's order or product through B's own URL
    assert client.get(f"{API}/tenants/{tid_b}/orders/{oid}", headers=owner_b).status_code == 404
    assert client.post(f"{API}/tenants/{tid_b}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner_b).status_code == 404
    assert client.post(f"{API}/tenants/{tid_b}/inventory/adjust", json={"product_id": product_a["id"], "delta": 1}, headers=owner_b).status_code == 404
    assert client.get(f"{API}/tenants/{tid_b}/orders", headers=owner_b).json()["total"] == 0


def test_staff_endpoints_need_login(client, db_session_factory):
    _, tid, _ = store(client, db_session_factory, stock=None)
    assert client.get(f"{API}/tenants/{tid}/orders").status_code == 401
    assert client.get(f"{API}/tenants/{tid}/inventory").status_code == 401


def test_order_list_filters_and_validates_status(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    checkout(client)
    assert client.get(f"{API}/tenants/{tid}/orders?status=pending_payment", headers=owner).json()["total"] == 1
    assert client.get(f"{API}/tenants/{tid}/orders?status=cancelled", headers=owner).json()["total"] == 0
    assert client.get(f"{API}/tenants/{tid}/orders?status=bogus", headers=owner).status_code == 422
