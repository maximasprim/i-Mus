"""Shipments: adding parcels, dispatch/delivery of the order, shopper view, email, webhooks. Written without a database to run them on."""
import uuid

from app.notifications.models import EmailOutbox
from app.orders.models import Order
from tests.conftest import API, signup
from tests.test_orders_inventory import checkout, first_order, host, store
from tests.test_webhooks import Recorder, run


def order_in(client, factory, owner, tid, status="ready_for_dispatch", email="jane@example.com"):
    r = client.post(f"{API}/storefront/checkout", headers=host("farm"), json={"items": [{"product_slug": "tomatoes", "quantity": 1}], "customer_name": "Jane", "customer_phone": "0712345678", "customer_email": email, "delivery": {"method": "pickup"}})
    assert r.status_code == 201, r.text
    oid = first_order(client, owner, tid)["id"]
    with factory() as db:
        o = db.get(Order, uuid.UUID(oid))
        o.status = status
        db.commit()
    return oid, r.json()


def parcels(tid, oid):
    return f"{API}/tenants/{tid}/orders/{oid}/shipments"


def test_first_parcel_dispatches_the_order_and_emails_the_customer(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    r = client.post(parcels(tid, oid), json={"carrier": "G4S", "tracking_number": "AB-123", "tracking_url": "https://track.example.com/AB-123"}, headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["order_status"] == "dispatched" and r.json()["status"] == "shipped"
    assert client.get(f"{API}/tenants/{tid}/orders/{oid}", headers=owner).json()["status"] == "dispatched"
    with db_session_factory() as db:
        mails = db.query(EmailOutbox).filter(EmailOutbox.subject.like("%on its way%")).all()
    assert len(mails) == 1 and "AB-123" in mails[0].body and mails[0].to_email == "jane@example.com"


def test_notify_can_be_turned_off(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    client.post(parcels(tid, oid), json={"carrier": "Own delivery", "notify": False}, headers=owner)
    with db_session_factory() as db:
        assert db.query(EmailOutbox).filter(EmailOutbox.subject.like("%on its way%")).count() == 0


def test_cannot_ship_an_unpaid_or_cancelled_order(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid, status="pending_payment")
    r = client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner)
    assert r.status_code == 422 and "not been paid" in r.json()["error"]["detail"]
    for status in ("processing", "cancelled"):
        with db_session_factory() as db:
            db.get(Order, uuid.UUID(oid)).status = status
            db.commit()
        assert client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner).status_code == 422, status


def test_bad_parcel_details_are_422(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    for body in ({"carrier": ""}, {"carrier": "G4S", "tracking_url": "http://insecure.example.com"}, {"carrier": "G4S", "tracking_number": "x"}, {"carrier": "G4S", "tracking_url": "https://u:p@x.example.com"}):
        assert client.post(parcels(tid, oid), json=body, headers=owner).status_code == 422, body


def test_delivering_every_parcel_delivers_the_order(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    a = client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner).json()["id"]
    b = client.post(parcels(tid, oid), json={"carrier": "Sendy"}, headers=owner).json()["id"]
    r = client.patch(f"{API}/tenants/{tid}/shipments/{a}", json={"status": "delivered"}, headers=owner)
    assert r.json()["status"] == "delivered" and r.json()["order_status"] == "dispatched"  # one parcel is still travelling
    r = client.patch(f"{API}/tenants/{tid}/shipments/{b}", json={"status": "delivered"}, headers=owner)
    assert r.json()["order_status"] == "delivered"
    assert client.patch(f"{API}/tenants/{tid}/shipments/{b}", json={"status": "shipped"}, headers=owner).status_code == 422


def test_shopper_sees_parcels_when_tracking_an_order(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, placed = order_in(client, db_session_factory, owner, tid)
    client.post(parcels(tid, oid), json={"carrier": "G4S", "tracking_number": "AB-123", "note": "internal only"}, headers=owner)
    r = client.get(f"{API}/storefront/orders/{placed['order_number']}", headers={**host("farm"), "X-Order-Token": placed["tracking_token"]})
    assert r.status_code == 200
    s = r.json()["shipments"]
    assert len(s) == 1 and s[0]["carrier"] == "G4S" and s[0]["tracking_number"] == "AB-123" and "internal" not in r.text


def test_delete_only_before_delivery(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    a = client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner).json()["id"]
    b = client.post(parcels(tid, oid), json={"carrier": "Sendy"}, headers=owner).json()["id"]
    client.patch(f"{API}/tenants/{tid}/shipments/{b}", json={"status": "delivered"}, headers=owner)
    assert client.delete(f"{API}/tenants/{tid}/shipments/{b}", headers=owner).status_code == 422
    assert client.delete(f"{API}/tenants/{tid}/shipments/{a}", headers=owner).status_code == 204
    assert len(client.get(parcels(tid, oid), headers=owner).json()["shipments"]) == 1


def test_shipments_belong_to_their_shop(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory, "farm")
    owner2, tid2, _ = store(client, db_session_factory, "shoes")
    oid, _ = order_in(client, db_session_factory, owner, tid)
    sid = client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner).json()["id"]
    assert client.patch(f"{API}/tenants/{tid2}/shipments/{sid}", json={"status": "delivered"}, headers=owner2).status_code == 404
    assert client.get(parcels(tid2, oid), headers=owner2).status_code == 404
    outsider = signup(client, "outsider@example.com")
    assert client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=outsider).status_code in (403, 404)


def test_shipment_webhooks(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    client.post(f"{API}/tenants/{tid}/webhooks", json={"url": "https://hooks.example.com/in", "events": ["shipment.shipped", "shipment.delivered"]}, headers=owner)
    oid, _ = order_in(client, db_session_factory, owner, tid)
    sid = client.post(parcels(tid, oid), json={"carrier": "G4S"}, headers=owner).json()["id"]
    client.patch(f"{API}/tenants/{tid}/shipments/{sid}", json={"status": "delivered"}, headers=owner)
    sender = Recorder()
    run(db_session_factory, tid, sender)
    assert sorted(h["X-Webhook-Event"] for _, h, _ in sender.calls) == ["shipment.delivered", "shipment.shipped"]
