"""Ledger, refunds and manual review of held payments. Written without being able to run them."""
import pytest
from sqlalchemy import text

from tests.conftest import API, set_plan, signup
from tests.test_orders_inventory import first_order
from tests.test_payments import attempts, cb, pay, place, status_of  # noqa: F401  (daraja fixture comes from conftest)


def paid_order(client, factory, daraja):
    owner, tid, placed, h = place(client, factory)
    assert pay(client, placed, h).status_code == 202
    assert cb(client, tid).status_code == 200
    oid = first_order(client, owner, tid)["id"]
    return owner, tid, oid


def refund(client, owner, tid, oid, amount=15000, ref="RFD1234567", **extra):
    return client.post(f"{API}/tenants/{tid}/orders/{oid}/refunds", json={"amount_minor": amount, "mpesa_reference": ref, **extra}, headers=owner)


def money(client, owner, tid, oid):
    return client.get(f"{API}/tenants/{tid}/orders/{oid}/money", headers=owner).json()


def test_payment_writes_a_sale_to_the_ledger(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    assert money(client, owner, tid, oid) == {"paid_minor": 15000, "refunded_minor": 0, "refundable_minor": 15000}


def test_full_refund_marks_the_order_refunded(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    r = refund(client, owner, tid, oid)
    assert r.status_code == 201, r.text
    assert r.json()["order_status"] == "refunded"
    assert r.json()["refundable_minor"] == 0
    assert status_of(client, owner, tid) == "refunded"


def test_partial_then_final_refund(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    assert refund(client, owner, tid, oid, amount=5000, ref="RFD0000001").json()["order_status"] == "partially_refunded"
    r = refund(client, owner, tid, oid, amount=10000, ref="RFD0000002")
    assert r.status_code == 201, r.text
    assert r.json()["order_status"] == "refunded"
    listed = client.get(f"{API}/tenants/{tid}/orders/{oid}/refunds", headers=owner).json()
    assert [x["amount_minor"] for x in listed] == [5000, 10000]


def test_cannot_refund_more_than_was_paid(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    assert refund(client, owner, tid, oid, amount=15001).status_code == 422
    assert refund(client, owner, tid, oid, amount=10000, ref="RFD0000001").status_code == 201
    assert refund(client, owner, tid, oid, amount=5001, ref="RFD0000002").status_code == 422
    assert money(client, owner, tid, oid)["refunded_minor"] == 10000


def test_same_mpesa_code_cannot_be_recorded_twice(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    assert refund(client, owner, tid, oid, amount=5000).status_code == 201
    r = refund(client, owner, tid, oid, amount=5000, ref="rfd1234567")  # same code, different case
    assert r.status_code == 409
    assert money(client, owner, tid, oid)["refunded_minor"] == 5000


@pytest.mark.parametrize("ref", ["", "SHORT", "has space!!", "TOOLONGCODE123"])
def test_refund_code_must_look_like_an_mpesa_code(client, db_session_factory, daraja, ref):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    assert refund(client, owner, tid, oid, ref=ref).status_code == 422


def test_unpaid_order_cannot_be_refunded(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    oid = first_order(client, owner, tid)["id"]
    r = refund(client, owner, tid, oid)
    assert r.status_code == 422
    assert "No payment" in r.json()["error"]["detail"]


def test_late_payment_on_a_cancelled_order_can_be_refunded(client, db_session_factory, daraja):
    owner, tid, placed, h = place(client, db_session_factory)
    pay(client, placed, h)
    oid = first_order(client, owner, tid)["id"]
    assert client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": "cancelled"}, headers=owner).status_code == 200
    cb(client, tid)  # money arrives after the cancellation
    assert status_of(client, owner, tid) == "cancelled"
    assert money(client, owner, tid, oid)["paid_minor"] == 15000
    assert refund(client, owner, tid, oid).status_code == 201
    assert status_of(client, owner, tid) == "cancelled"
    assert money(client, owner, tid, oid)["refundable_minor"] == 0


def test_only_authorised_staff_can_refund(client, db_session_factory, daraja):
    owner, tid, oid = paid_order(client, db_session_factory, daraja)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    support = signup(client, "support@example.com")
    assert client.post(f"{API}/tenants/{tid}/members", json={"email": "support@example.com", "role_key": "customer_support"}, headers=owner).status_code == 201
    assert refund(client, support, tid, oid).status_code == 403
    outsider = signup(client, "outsider@example.com")
    assert refund(client, outsider, tid, oid).status_code == 404
    accountant = signup(client, "acct@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "acct@example.com", "role_key": "accountant"}, headers=owner)
    assert refund(client, accountant, tid, oid).status_code == 201


def test_ledger_rejects_edits_and_deletes(client, db_session_factory, daraja):
    paid_order(client, db_session_factory, daraja)
    with db_session_factory() as db:
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("UPDATE ledger_entries SET amount_minor = 1"))
        db.rollback()
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("DELETE FROM ledger_entries"))
        db.rollback()


# ---------- manual review of held payments ----------

def held_order(client, factory, daraja):
    owner, tid, placed, h = place(client, factory)
    pay(client, placed, h)
    assert cb(client, tid, amount=149).status_code == 200  # wrong amount: held for review
    oid = first_order(client, owner, tid)["id"]
    a = attempts(client, owner, tid)[0]
    assert a["status"] == "needs_review"
    return owner, tid, oid, a["id"]


def resolve(client, owner, tid, oid, aid, **body):
    return client.post(f"{API}/tenants/{tid}/orders/{oid}/payments/{aid}/resolve", json=body, headers=owner)


def test_staff_can_confirm_a_held_payment(client, db_session_factory, daraja):
    owner, tid, oid, aid = held_order(client, db_session_factory, daraja)
    r = resolve(client, owner, tid, oid, aid, action="confirm", receipt="stm0000001")
    assert r.status_code == 200, r.text
    assert r.json() == {"outcome": "confirmed", "order_status": "paid"}
    assert money(client, owner, tid, oid)["paid_minor"] == 15000
    assert resolve(client, owner, tid, oid, aid, action="confirm", receipt="STM0000002").status_code == 409


def test_confirm_needs_a_valid_unused_receipt(client, db_session_factory, daraja):
    owner, tid, oid, aid = held_order(client, db_session_factory, daraja)
    assert resolve(client, owner, tid, oid, aid, action="confirm").status_code == 422
    assert resolve(client, owner, tid, oid, aid, action="confirm", receipt="bad").status_code == 422
    assert status_of(client, owner, tid) == "payment_processing"


def test_staff_can_reject_a_held_payment(client, db_session_factory, daraja):
    owner, tid, oid, aid = held_order(client, db_session_factory, daraja)
    r = resolve(client, owner, tid, oid, aid, action="reject")
    assert r.json() == {"outcome": "rejected", "order_status": "pending_payment"}
    assert money(client, owner, tid, oid)["paid_minor"] == 0
