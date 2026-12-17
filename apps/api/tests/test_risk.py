"""Risk flags: deterministic, review-only, never automatic. Written without being able to run them (see docs/status.md)."""
import uuid

from app.core.db import utcnow
from tests.conftest import API, make_tenant, signup
from tests.test_analytics import place, shop

PHONE = "254712345678"


def flags(client, owner, tid):
    r = client.get(f"{API}/tenants/{tid}/risk/flags", headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


def add_failures(factory, tid, n, phone=PHONE):
    from sqlalchemy import select

    from app.orders.models import Order
    from app.payments.models import PaymentAttempt

    with factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid)).order_by(Order.number))
        for _ in range(n):
            db.add(PaymentAttempt(tenant_id=o.tenant_id, order_id=o.id, phone=phone, amount_minor=15000, currency="KES", status="failed", created_at=utcnow()))
        db.commit()


def test_quiet_shop_has_no_flags_and_nothing_automatic(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    b = flags(client, owner, tid)
    assert b["items"] == [] and b["automatic_actions"] is False and b["uses_ai"] is False


def test_repeated_payment_failures_are_flagged_with_masked_phone(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    add_failures(db_session_factory, tid, 3)
    b = flags(client, owner, tid)
    f = b["items"][0]
    assert f["rule"] == "payment_failures" and f["count"] == 3 and f["status"] == "open"
    assert PHONE not in str(b)


def test_two_failures_are_not_enough(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    add_failures(db_session_factory, tid, 2)
    assert flags(client, owner, tid)["items"] == []


def test_dismissed_flag_hidden_until_it_gets_worse(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    add_failures(db_session_factory, tid, 3)
    key = flags(client, owner, tid)["items"][0]["subject_key"]
    r = client.post(f"{API}/tenants/{tid}/risk/reviews", json={"subject_key": key, "status": "dismissed", "note": "Customer called, wrong PIN"}, headers=owner)
    assert r.status_code == 200, r.text
    assert flags(client, owner, tid)["items"] == []
    add_failures(db_session_factory, tid, 1)
    again = flags(client, owner, tid)["items"]
    assert len(again) == 1 and again[0]["count"] == 4 and again[0]["status"] == "open"


def test_watching_flag_stays_visible_with_its_note(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    add_failures(db_session_factory, tid, 3)
    key = flags(client, owner, tid)["items"][0]["subject_key"]
    client.post(f"{API}/tenants/{tid}/risk/reviews", json={"subject_key": key, "status": "watching", "note": "Will call"}, headers=owner)
    f = flags(client, owner, tid)["items"][0]
    assert f["status"] == "watching" and f["note"] == "Will call"


def test_cannot_review_a_flag_that_is_not_raised(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    r = client.post(f"{API}/tenants/{tid}/risk/reviews", json={"subject_key": "payment_failures:deadbeefdeadbeef", "status": "dismissed"}, headers=owner)
    assert r.status_code == 404


def test_bad_review_input_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    assert client.post(f"{API}/tenants/{tid}/risk/reviews", json={"subject_key": "abc", "status": "block_customer"}, headers=owner).status_code == 422
    assert client.post(f"{API}/tenants/{tid}/risk/reviews", json={"subject_key": "abc", "status": "dismissed", "extra": 1}, headers=owner).status_code == 422


def test_large_stock_write_down_flagged(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = next(x for x in client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"] if x["slug"] == "tomatoes")
    client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "delta": 100}, headers=owner)
    client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "delta": -30}, headers=owner)
    rules = {f["rule"] for f in flags(client, owner, tid)["items"]}
    assert "stock_drop" in rules


def test_flags_are_per_shop_and_private(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    add_failures(db_session_factory, tid, 3)
    rival = signup(client, "rival@example.com")
    rtid = make_tenant(client, rival, "rival")
    assert flags(client, rival, rtid)["items"] == []
    assert client.get(f"{API}/tenants/{tid}/risk/flags", headers=rival).status_code == 404
