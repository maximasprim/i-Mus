"""Refund with 'goods came back': stock returns to the shelf only when staff say so. Written, not run."""
import uuid

from tests.conftest import API
from tests.test_orders_inventory import checkout, first_order, host, store
from tests.test_payments import cb, pay
from tests.test_refunds import refund
from app.orders.models import Order


def delivered_order(client, factory, daraja, stock=5):
    owner, tid, _ = store(client, factory, stock=stock)
    placed = checkout(client, qty=1).json()
    assert pay(client, placed, {**host("farm"), "X-Order-Token": placed["tracking_token"]}).status_code == 202
    assert cb(client, tid).status_code == 200
    oid = first_order(client, owner, tid)["id"]
    with factory() as db:
        db.get(Order, uuid.UUID(oid)).status = "ready_for_dispatch"
        db.commit()
    for to in ("dispatched", "delivered"):
        r = client.post(f"{API}/tenants/{tid}/orders/{oid}/transition", json={"to": to}, headers=owner)
        assert r.status_code == 200, r.text
    return owner, tid, oid


def on_hand(client, owner, tid):
    return client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["on_hand"]


def test_money_only_refund_leaves_stock_alone(client, db_session_factory, daraja):
    owner, tid, oid = delivered_order(client, db_session_factory, daraja)
    assert on_hand(client, owner, tid) == 4
    assert refund(client, owner, tid, oid).status_code == 201
    assert on_hand(client, owner, tid) == 4


def test_full_refund_with_restock_puts_goods_back(client, db_session_factory, daraja):
    owner, tid, oid = delivered_order(client, db_session_factory, daraja)
    r = refund(client, owner, tid, oid, restock=True)
    assert r.status_code == 201, r.text
    assert on_hand(client, owner, tid) == 5
    kinds = [m["kind"] for m in client.get(f"{API}/tenants/{tid}/inventory/movements", headers=owner).json()["items"]]
    assert "return" in kinds


def test_partial_refund_cannot_restock(client, db_session_factory, daraja):
    owner, tid, oid = delivered_order(client, db_session_factory, daraja)
    r = refund(client, owner, tid, oid, amount=5000, restock=True)
    assert r.status_code == 422
    assert on_hand(client, owner, tid) == 4
    # nothing was recorded either: the whole request is refused
    assert client.get(f"{API}/tenants/{tid}/orders/{oid}/refunds", headers=owner).json() == []


def test_restock_twice_is_refused(client, db_session_factory, daraja):
    owner, tid, oid = delivered_order(client, db_session_factory, daraja)
    assert refund(client, owner, tid, oid, amount=5000, ref="RFD0000001").status_code == 201
    assert refund(client, owner, tid, oid, amount=10000, ref="RFD0000002", restock=True).status_code == 201
    assert on_hand(client, owner, tid) == 5
