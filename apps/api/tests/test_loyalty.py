"""Loyalty points, redeeming into a one-time code, and referrals. Written without a database to run them on."""
import uuid

from sqlalchemy import select

from app.orders import service as orders
from app.orders.models import Order
from tests.conftest import API, signup
from tests.test_orders_inventory import first_order, host, store
from tests.test_payments import cb, pay
from tests.test_shopper_accounts import BASE, PW, join

L = f"{API}/storefront/loyalty"
ON = {"enabled": True, "earn_pct": 20, "min_redeem_points": 10, "referrals_enabled": True, "referrer_points": 100, "referred_points": 50, "referrer_monthly_cap": 2}


def setup(client, factory, **over):
    owner, tid, _ = store(client, factory, stock=None)
    r = client.put(f"{API}/tenants/{tid}/loyalty/settings", json={**ON, **over}, headers=owner)
    assert r.status_code == 200, r.text
    return owner, tid


def order_as(client, h, qty=1, phone="0712345678"):
    r = client.post(f"{API}/storefront/checkout", headers=h, json={"items": [{"product_slug": "tomatoes", "quantity": qty}], "customer_name": "Jane", "customer_phone": phone, "delivery": {"method": "pickup"}})
    assert r.status_code == 201, r.text
    return r.json()


def mark_paid(factory, tid, number):
    with factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid), Order.number == number))
        orders.transition(db, o, "paid", by_system=True)
        db.commit()


def balance(client, h):
    return client.get(L, headers=h).json()["balance"]


def test_off_by_default_no_points_and_endpoint_says_so(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, stock=None)
    h = join(client)
    placed = order_as(client, h)
    mark_paid(db_session_factory, tid, placed["order_number"])
    assert client.get(L, headers=h).json() == {"enabled": False}
    assert client.post(f"{L}/redeem", json={"points": 10}, headers=h).status_code == 404


def test_paying_earns_points_once(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    h = join(client)
    placed = order_as(client, h, qty=2)
    assert balance(client, h) == 0                      # unpaid orders earn nothing
    mark_paid(db_session_factory, tid, placed["order_number"])
    first = balance(client, h)
    assert first > 0
    mark_paid_again = db_session_factory
    with mark_paid_again() as db:  # a repeated "paid" signal must not pay out twice
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid)))
        from app.loyalty import service

        service.on_paid(db, o)
        db.commit()
    assert balance(client, h) == first


def test_guest_orders_earn_nothing(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    placed = order_as(client, host("farm"))
    mark_paid(db_session_factory, tid, placed["order_number"])
    h = join(client)
    assert balance(client, h) == 0


def test_redeem_makes_a_one_time_code_that_checkout_accepts(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    h = join(client)
    placed = order_as(client, h, qty=3)
    mark_paid(db_session_factory, tid, placed["order_number"])
    pts = balance(client, h)
    assert client.post(f"{L}/redeem", json={"points": pts + 1}, headers=h).status_code == 422
    assert client.post(f"{L}/redeem", json={"points": 1}, headers=h).status_code == 422          # under the minimum
    assert client.post(f"{L}/redeem", json={"points": "ten"}, headers=h).status_code == 422
    r = client.post(f"{L}/redeem", json={"points": pts}, headers=h)
    assert r.status_code == 201, r.text
    code = r.json()["code"]
    assert code.startswith("LP") and balance(client, h) == 0
    assert client.get(L, headers=h).json()["codes"][0]["usable"] is True
    used = client.post(f"{API}/storefront/checkout", headers=h, json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane", "customer_phone": "0712345678", "delivery": {"method": "pickup"}, "promo_code": code})
    assert used.status_code == 201 and used.json()["discount_minor"] > 0
    again = client.post(f"{API}/storefront/checkout", headers=host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Other", "customer_phone": "0722000111", "delivery": {"method": "pickup"}, "promo_code": code})
    assert again.status_code == 422                                                              # one use only


def test_a_refund_takes_back_points(client, db_session_factory, daraja):
    owner, tid = setup(client, db_session_factory)
    h = join(client)
    placed = order_as(client, h)
    assert pay(client, placed, {**host("farm"), "X-Order-Token": placed["tracking_token"]}).status_code == 202
    assert cb(client, tid).status_code == 200
    earned = balance(client, h)
    assert earned > 0
    oid = first_order(client, owner, tid)["id"]
    total = placed["total_minor"]
    r = client.post(f"{API}/tenants/{tid}/orders/{oid}/refunds", json={"amount_minor": total, "mpesa_reference": "RFD1234567"}, headers=owner)
    assert r.status_code in (200, 201), r.text
    assert balance(client, h) == 0


def test_referral_rewards_both_once_and_respects_the_cap(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    alice = join(client, email="alice@example.com")
    code = client.get(L, headers=alice).json()["referral"]["code"]
    assert client.get(L, headers=alice).json()["referral"]["code"] == code     # stable
    r = client.post(f"{BASE}/register", json={"email": "bob@example.com", "password": PW, "referral_code": code.lower()}, headers=host("farm"))
    assert r.status_code == 201
    bob = {**host("farm"), "Authorization": f"Bearer {r.json()['token']}"}
    assert balance(client, alice) == 0 and client.get(L, headers=alice).json()["referral"]["pending"] == 1
    placed = order_as(client, bob, phone="0722000111")
    mark_paid(db_session_factory, tid, placed["order_number"])
    assert balance(client, alice) == 100
    assert balance(client, bob) >= 50
    placed2 = order_as(client, bob, phone="0722000111")
    mark_paid(db_session_factory, tid, placed2["order_number"])
    assert balance(client, alice) == 100                                       # rewarded once only
    stats = client.get(L, headers=alice).json()["referral"]
    assert stats["rewarded"] == 1 and stats["pending"] == 0


def test_self_and_bad_referrals_are_ignored(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    alice = join(client, email="alice@example.com")
    code = client.get(L, headers=alice).json()["referral"]["code"]
    for email in ("alice+2@example.com",):
        r = client.post(f"{BASE}/register", json={"email": email, "password": PW, "referral_code": code}, headers=host("farm"))
        assert r.status_code == 201                                           # sign-up still works...
    r = client.post(f"{BASE}/register", json={"email": "c@example.com", "password": PW, "referral_code": "RNOSUCH1"}, headers=host("farm"))
    assert r.status_code == 201
    assert client.get(L, headers=alice).json()["referral"]["pending"] == 0     # ...but nothing was recorded


def test_referral_cap_gives_the_newcomer_points_but_not_the_referrer(client, db_session_factory):
    owner, tid = setup(client, db_session_factory, referrer_monthly_cap=1)
    alice = join(client, email="alice@example.com")
    code = client.get(L, headers=alice).json()["referral"]["code"]
    for n, email in enumerate(("b1@example.com", "b2@example.com")):
        r = client.post(f"{BASE}/register", json={"email": email, "password": PW, "referral_code": code}, headers=host("farm"))
        h = {**host("farm"), "Authorization": f"Bearer {r.json()['token']}"}
        placed = order_as(client, h, phone=f"07220001{n}1")
        mark_paid(db_session_factory, tid, placed["order_number"])
        assert balance(client, h) >= 50
    assert balance(client, alice) == 100                                       # the second referral was over the cap


def test_staff_settings_summary_and_adjustments(client, db_session_factory):
    owner, tid = setup(client, db_session_factory)
    h = join(client, email="jane@example.com")
    assert client.put(f"{API}/tenants/{tid}/loyalty/settings", json={**ON, "earn_pct": 0}, headers=owner).status_code == 422
    assert client.put(f"{API}/tenants/{tid}/loyalty/settings", json={"enabled": True}, headers=owner).status_code == 422
    assert client.post(f"{API}/tenants/{tid}/loyalty/adjust", json={"email": "jane@example.com", "points": 25, "note": "Goodwill gift"}, headers=owner).json()["balance"] == 25
    assert client.post(f"{API}/tenants/{tid}/loyalty/adjust", json={"email": "nobody@example.com", "points": 5, "note": "test x"}, headers=owner).status_code == 404
    assert client.post(f"{API}/tenants/{tid}/loyalty/adjust", json={"email": "jane@example.com", "points": 0, "note": "nothing"}, headers=owner).status_code == 422
    s = client.get(f"{API}/tenants/{tid}/loyalty", headers=owner).json()
    assert s["summary"]["points_outstanding"] == 25 and s["summary"]["liability_minor"] == 2500
    assert balance(client, h) == 25
    outsider = signup(client, "outsider@example.com")
    assert client.get(f"{API}/tenants/{tid}/loyalty", headers=outsider).status_code in (403, 404)
    assert client.post(f"{API}/tenants/{tid}/loyalty/adjust", json={"email": "jane@example.com", "points": 5, "note": "sneaky"}, headers=outsider).status_code in (403, 404)


def test_points_belong_to_one_shop(client, db_session_factory):
    owner, tid = setup(client, db_session_factory, )
    owner2, tid2 = None, None
    store(client, db_session_factory, "shoes")
    h = join(client, email="jane@example.com")
    client.post(f"{API}/tenants/{tid}/loyalty/adjust", json={"email": "jane@example.com", "points": 40, "note": "gift for jane"}, headers=owner)
    other = join(client, "shoes", "jane@example.com")
    assert client.get(L, headers=other).json() == {"enabled": False}           # the other shop has no programme and no shared balance
    assert balance(client, h) == 40
