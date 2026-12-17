"""Disputes and seller replies. Written without being able to run them (see docs/status.md)."""
import uuid

from tests.conftest import API, make_product, make_tenant, publish_tenant, set_plan, signup
from tests.test_marketplace import _seed_sale, approved_vendor, market, vendors
from tests.test_orders_inventory import checkout, host


def paid_vendor_order(client, factory, slug):
    owner, tid = market(client, factory, slug=slug)
    vid = approved_vendor(client, owner, tid, shop=slug)
    product = make_product(client, owner, tid, "tomatoes", status="published", vendor_id=vid, price_minor=10000)
    r = checkout(client, slug=slug)
    assert r.status_code == 201, r.text
    token, number = r.json()["tracking_token"], r.json()["order_number"]
    oid = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]["id"]
    _seed_sale(factory, tid, oid, 10000)
    from app.orders.models import Order
    with factory() as db:  # mark the order paid directly (the payment path is covered elsewhere)
        o = db.get(Order, uuid.UUID(oid))
        o.status = "paid"
        db.commit()
    return owner, tid, vid, product, token, number


def test_dispute_flow_shopper_seller_staff(client, db_session_factory):
    owner, tid, vid, product, token, number = paid_vendor_order(client, db_session_factory, "disp1")
    seller = signup(client, "disp-seller@example.com")
    assert client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "disp-seller@example.com"}, headers=owner).status_code == 201
    h = {**host("disp1"), "X-Order-Token": token}
    assert client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "damaged", "message": "Jar arrived broken"}, headers={**host("disp1"), "X-Order-Token": "wrong"}).status_code == 404
    assert client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "damaged", "message": "short"}, headers=h).status_code == 422
    assert client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "damaged", "message": "Jar arrived broken", "product_id": str(uuid.uuid4())}, headers=h).status_code == 422
    r = client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "damaged", "message": "Jar arrived broken", "product_id": product["id"]}, headers=h)
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    assert client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "damaged", "message": "Jar arrived broken again", "product_id": product["id"]}, headers=h).status_code == 409
    # the seller sees and replies to it, once
    assert [d["id"] for d in client.get(f"{API}/tenants/{tid}/seller/disputes", headers=seller).json()["disputes"]] == [did]
    assert client.post(f"{API}/tenants/{tid}/seller/disputes/{did}/reply", json={"message": "Sorry, we will resend it"}, headers=seller).status_code == 200
    assert client.post(f"{API}/tenants/{tid}/seller/disputes/{did}/reply", json={"message": "Sorry again"}, headers=seller).status_code == 409
    shown = client.get(f"{API}/storefront/orders/{number}/disputes", headers=h).json()["disputes"][0]
    assert shown["status"] == "seller_replied" and shown["seller_reply"] == "Sorry, we will resend it"
    # shop staff decide
    assert client.get(f"{API}/tenants/{tid}/disputes", headers=seller).status_code == 403
    listed = client.get(f"{API}/tenants/{tid}/disputes", headers=owner).json()["disputes"]
    assert listed[0]["order_number"] == number and listed[0]["vendor"] == "Mama Njeri Spices"
    assert client.post(f"{API}/tenants/{tid}/disputes/{did}/resolve", json={"outcome": "refund"}, headers=owner).status_code == 422
    done = client.post(f"{API}/tenants/{tid}/disputes/{did}/resolve", json={"outcome": "refund", "note": "Photos show damage"}, headers=owner)
    assert done.status_code == 200 and done.json()["status"] == "resolved_refund"
    assert client.post(f"{API}/tenants/{tid}/disputes/{did}/resolve", json={"outcome": "no_action", "note": "changed my mind"}, headers=owner).status_code == 409


def test_seller_cannot_touch_another_sellers_dispute_and_unpaid_orders_are_refused(client, db_session_factory):
    owner, tid, vid, product, token, number = paid_vendor_order(client, db_session_factory, "disp2")
    h = {**host("disp2"), "X-Order-Token": token}
    did = client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "wrong_item", "message": "Got the wrong thing"}, headers=h).json()["id"]
    other = signup(client, "stranger-seller@example.com")
    assert client.post(f"{API}/tenants/{tid}/seller/disputes/{did}/reply", json={"message": "hello there"}, headers=other).status_code == 404
    from app.orders.models import Order
    with db_session_factory() as db:
        for o in db.query(Order).all():
            o.status = "pending_payment"
        db.commit()
    assert client.post(f"{API}/storefront/orders/{number}/disputes", json={"reason": "other", "message": "Something is wrong"}, headers=h).status_code == 409


def test_child_orders_allocation_and_fulfilment(client, db_session_factory):
    owner, tid, vid, product, token, number = paid_vendor_order(client, db_session_factory, "parts1")
    seller = signup(client, "parts-seller@example.com")
    client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "parts-seller@example.com"}, headers=owner)
    # a paid order shows up for the seller, without the customer's details until accepted
    orders = client.get(f"{API}/tenants/{tid}/seller/orders", headers=seller).json()["orders"]
    assert len(orders) == 1 and orders[0]["status"] == "new" and "customer" not in orders[0] and orders[0]["units"] == 1
    pid = orders[0]["id"]
    assert client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "shipped"}, headers=seller).status_code == 409
    assert client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "rejected"}, headers=seller).status_code == 422
    done = client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "accepted"}, headers=seller)
    assert done.status_code == 200 and done.json()["customer"]["name"] == "Wanjiru"
    for step in ("packed", "shipped", "delivered"):
        assert client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": step}, headers=seller).json()["status"] == step
    assert client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "shipped"}, headers=seller).status_code == 409
    # shop staff see every seller's part; the seller cannot
    staff = client.get(f"{API}/tenants/{tid}/vendor-orders", headers=owner).json()["orders"]
    assert [(p["vendor"], p["status"]) for p in staff] == [("Mama Njeri Spices", "delivered")]
    assert client.get(f"{API}/tenants/{tid}/vendor-orders", headers=seller).status_code == 403
    other = signup(client, "parts-stranger@example.com")
    assert client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "packed"}, headers=other).status_code == 404


def test_shop_only_orders_create_no_parts(client, db_session_factory):
    owner, tid = market(client, db_session_factory, slug="parts2")
    make_product(client, owner, tid, "tomatoes", status="published")
    assert checkout(client, slug="parts2").status_code == 201
    assert client.get(f"{API}/tenants/{tid}/vendor-orders", headers=owner).json()["orders"] == []


def test_vendor_performance_report(client, db_session_factory):
    owner, tid, vid, product, token, number = paid_vendor_order(client, db_session_factory, "perf1")
    seller = signup(client, "perf-seller@example.com")
    client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "perf-seller@example.com"}, headers=owner)
    pid = client.get(f"{API}/tenants/{tid}/seller/orders", headers=seller).json()["orders"][0]["id"]
    client.post(f"{API}/tenants/{tid}/seller/orders/{pid}/status", json={"to": "accepted"}, headers=seller)
    rep = client.get(f"{API}/tenants/{tid}/vendors/performance", headers=owner)
    assert rep.status_code == 200, rep.text
    row = rep.json()["vendors"][0]
    assert row["name"] == "Mama Njeri Spices" and row["orders"] == 1 and row["gross_minor"] == 10000
    assert row["acceptance_rate_pct"] == 100.0 and row["delivered_rate_pct"] == 0.0 and row["refund_rate_pct"] == 0.0
    assert client.get(f"{API}/tenants/{tid}/vendors/performance", headers=seller).status_code == 403


PDF = b"%PDF-1.4\n%test document"


def test_seller_documents_upload_review_and_verification(client, db_session_factory):
    owner, tid = market(client, db_session_factory, slug="docs1")
    vid = approved_vendor(client, owner, tid, shop="docs1")
    seller = signup(client, "docs-seller@example.com")
    client.post(f"{API}/tenants/{tid}/vendors/{vid}/login", json={"email": "docs-seller@example.com"}, headers=owner)
    up = lambda kind, data=PDF: client.post(f"{API}/tenants/{tid}/seller/documents", params={"kind": kind, "filename": "scan.pdf"}, content=data, headers={**seller, "Content-Type": "application/pdf"})
    assert up("id_document", b"<html>nope</html>").status_code == 422
    assert up("selfie").status_code == 422
    a, b = up("id_document"), up("business_registration")
    assert a.status_code == 201 and b.status_code == 201, a.text
    assert vendors(client, owner, tid)[0]["verified"] is False and vendors(client, owner, tid)[0]["documents_pending"] == 2
    # staff can read the file; the seller's account cannot use the staff route
    got = client.get(f"{API}/tenants/{tid}/vendors/{vid}/documents/{a.json()['id']}/content", headers=owner)
    assert got.status_code == 200 and got.content == PDF and got.headers["content-type"] == "application/pdf"
    assert client.get(f"{API}/tenants/{tid}/vendors/{vid}/documents/{a.json()['id']}/content", headers=seller).status_code == 403
    rev = lambda d, dec, note="": client.post(f"{API}/tenants/{tid}/vendors/{vid}/documents/{d['id']}/review", json={"decision": dec, "note": note}, headers=owner)
    assert rev(a.json(), "reject").status_code == 422
    assert rev(a.json(), "reject", "Scan is too dark").status_code == 200
    assert rev(a.json(), "accept").status_code == 409  # already reviewed
    assert client.delete(f"{API}/tenants/{tid}/seller/documents/{a.json()['id']}", headers=seller).status_code == 204
    again = up("id_document")
    assert rev(again.json(), "accept").status_code == 200
    assert vendors(client, owner, tid)[0]["verified"] is False  # business registration still pending
    assert rev(b.json(), "accept").status_code == 200
    assert vendors(client, owner, tid)[0]["verified"] is True
    assert client.delete(f"{API}/tenants/{tid}/seller/documents/{b.json()['id']}", headers=seller).status_code == 409  # accepted: part of the record
    mine = client.get(f"{API}/tenants/{tid}/seller/documents", headers=seller).json()
    assert mine["verified"] is True and len(mine["documents"]) == 2
    other = signup(client, "docs-stranger@example.com")
    assert client.get(f"{API}/tenants/{tid}/seller/documents", headers=other).status_code == 404
