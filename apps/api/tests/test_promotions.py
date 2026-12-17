"""Discount codes. Written without being able to run them (see docs/status.md)."""
import uuid
from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.core.ratelimit import limiter
from tests.conftest import API, make_product, make_tenant, publish_tenant, signup


@pytest.fixture(autouse=True)
def _reset_limiter():
    limiter.reset()
    yield
    limiter.reset()


def host(slug: str) -> dict:
    return {"X-Storefront-Host": f"{slug}.shop.test"}


def shop(client, factory, slug="farm", tax_bps=0):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    make_product(client, owner, tid, "tomatoes", status="published")  # KES 150.00 = 15000
    publish_tenant(factory, tid)
    if tax_bps:
        from app.tenancy.models import Tenant

        with factory() as db:
            t = db.get(Tenant, uuid.UUID(tid))
            t.settings = {**(t.settings or {}), "tax_rate_bps": tax_bps}
            db.commit()
    return owner, tid


def promo(client, owner, tid, **kw):
    body = {"code": "KARIBU10", "kind": "percent", "value": 1000, **kw}
    return client.post(f"{API}/tenants/{tid}/promotions", json=body, headers=owner)


def buy(client, slug="farm", code=None, qty=2, phone="0712345678", delivery=None):
    body = {
        "items": [{"product_slug": "tomatoes", "quantity": qty}], "customer_name": "Wanjiru", "customer_phone": phone,
        "delivery": delivery or {"method": "pickup"}, **({"promo_code": code} if code is not None else {}),
    }
    return client.post(f"{API}/storefront/checkout", json=body, headers=host(slug))


def uses(client, owner, tid):
    return client.get(f"{API}/tenants/{tid}/promotions", headers=owner).json()["items"][0]["times_used"]


# ---------- managing codes ----------

def test_create_normalises_code_and_rejects_duplicates(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    r = promo(client, owner, tid, code=" karibu 10 ")
    assert r.status_code == 201 and r.json()["code"] == "KARIBU10"
    assert promo(client, owner, tid).status_code == 409


def test_bad_codes_and_values_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    for bad in ({"code": "!!"}, {"kind": "percent", "value": 0}, {"kind": "percent", "value": 10001}, {"kind": "fixed", "value": 50},
                {"kind": "bogus"}, {"ends_at": "2020-01-01T00:00:00Z", "starts_at": "2021-01-01T00:00:00Z"}, {"extra": 1}):
        assert promo(client, owner, tid, **bad).status_code == 422, bad


def test_other_shop_cannot_see_or_edit(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    pid = promo(client, owner, tid).json()["id"]
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert client.get(f"{API}/tenants/{tid}/promotions", headers=other).status_code == 404
    assert client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"is_active": False}, headers=other).status_code == 404


def test_permissions():
    from app.iam.permissions import has_permission

    assert has_permission("marketing_manager", "promotions:write")
    assert not has_permission("store_manager", "promotions:write")
    assert not has_permission("customer_support", "promotions:read")


# ---------- checkout ----------

def test_percent_discount_reduces_total_and_is_recorded(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    promo(client, owner, tid)
    r = buy(client, code="karibu10")
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["subtotal_minor"], b["discount_minor"], b["total_minor"], b["promotion_code"]) == (30000, 3000, 27000, "KARIBU10")
    assert uses(client, owner, tid) == 1


def test_tax_applies_after_discount(client, db_session_factory):
    owner, tid = shop(client, db_session_factory, tax_bps=1600)
    promo(client, owner, tid, kind="fixed", value=10000)
    b = buy(client, code="KARIBU10").json()  # 30000 - 10000 = 20000; 16% = 3200
    assert (b["discount_minor"], b["tax_minor"], b["total_minor"]) == (10000, 3200, 23200)


def test_discount_never_exceeds_subtotal(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    promo(client, owner, tid, kind="fixed", value=900000)
    b = buy(client, code="KARIBU10", qty=1).json()
    assert (b["discount_minor"], b["total_minor"]) == (15000, 0)


def test_unknown_inactive_and_expired_codes(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    pid = promo(client, owner, tid).json()["id"]
    r = buy(client, code="NOPE123")
    assert r.status_code == 422 and r.json()["error"]["detail"]["code"] == "bad_promo"
    client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"is_active": False}, headers=owner)
    assert buy(client, code="KARIBU10").status_code == 422
    client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"is_active": True}, headers=owner)
    past = (utcnow() - timedelta(days=1)).isoformat()
    client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"ends_at": past}, headers=owner)
    assert "expired" in buy(client, code="KARIBU10").json()["error"]["detail"]["message"]


def test_minimum_spend(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    promo(client, owner, tid, min_subtotal_minor=50000)
    r = buy(client, code="KARIBU10", qty=2)
    assert r.status_code == 422 and "Spend at least" in r.json()["error"]["detail"]["message"]
    assert buy(client, code="KARIBU10", qty=4).status_code == 201


def test_max_uses_and_release_on_cancel(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    promo(client, owner, tid, max_uses=1)
    first = buy(client, code="KARIBU10", phone="0712345678").json()
    assert buy(client, code="KARIBU10", phone="0722000111").status_code == 422
    orders = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"]
    oid = next(o["id"] for o in orders if o["number"] == first["order_number"])
    assert client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner).status_code == 200
    assert uses(client, owner, tid) == 0
    assert buy(client, code="KARIBU10", phone="0722000111").status_code == 201


def test_per_customer_limit_is_by_phone(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    promo(client, owner, tid, per_customer_limit=1)
    assert buy(client, code="KARIBU10", phone="0712345678").status_code == 201
    r = buy(client, code="KARIBU10", phone="0712 345 678")
    assert r.status_code == 422 and "already used" in r.json()["error"]["detail"]["message"]
    assert buy(client, code="KARIBU10", phone="0722000111").status_code == 201


def test_max_uses_cannot_drop_below_uses(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    pid = promo(client, owner, tid, max_uses=5).json()["id"]
    buy(client, code="KARIBU10")
    buy(client, code="KARIBU10", phone="0722000111")
    assert client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"max_uses": 1}, headers=owner).status_code == 422
    assert client.patch(f"{API}/tenants/{tid}/promotions/{pid}", json={"max_uses": 2}, headers=owner).status_code == 200


def test_codes_do_not_cross_shops(client, db_session_factory):
    owner_a, tid_a = shop(client, db_session_factory, "farm")
    shop(client, db_session_factory, "dairy")
    promo(client, owner_a, tid_a)
    assert buy(client, slug="dairy", code="KARIBU10").status_code == 422


def test_blank_code_is_ignored(client, db_session_factory):
    shop(client, db_session_factory)
    b = buy(client, code="  ").json()
    assert b["discount_minor"] == 0 and b["promotion_code"] is None


def test_flat_delivery_fee_is_not_discounted(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    from app.tenancy.models import Tenant

    with db_session_factory() as db:
        t = db.get(Tenant, uuid.UUID(tid))
        t.settings = {**(t.settings or {}), "delivery_fee_minor": 20000}
        db.commit()
    promo(client, owner, tid, kind="fixed", value=10000)
    d = {"method": "delivery", "county": "Nairobi", "address_line": "Moi Ave 1"}
    b = buy(client, code="KARIBU10", delivery=d).json()
    assert (b["discount_minor"], b["delivery_fee_minor"], b["total_minor"]) == (10000, 20000, 40000)
