"""PDF downloads through the API. Written, not run."""
from tests.conftest import API
from tests.test_orders_inventory import checkout, store
from tests.test_marketplace import approved_vendor, market


def is_pdf(r) -> bool:
    return r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF-")


def test_receipt_pdf_for_staff(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    order = checkout(client).json()
    oid = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]["id"]
    r = client.get(f"{API}/tenants/{tid}/orders/{oid}/receipt.pdf", headers=owner)
    assert is_pdf(r), r.text[:200]
    assert f"receipt-{order['order_number']}.pdf" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store"


def test_receipt_is_not_available_to_other_shops_or_anonymous(client, db_session_factory):
    owner, tid, _ = store(client, db_session_factory)
    checkout(client)
    oid = client.get(f"{API}/tenants/{tid}/orders", headers=owner).json()["items"][0]["id"]
    assert client.get(f"{API}/tenants/{tid}/orders/{oid}/receipt.pdf").status_code == 401
    other, otid, _ = store(client, db_session_factory, slug="other")
    assert client.get(f"{API}/tenants/{tid}/orders/{oid}/receipt.pdf", headers=other).status_code == 404


def test_seller_statement_pdfs(client, db_session_factory):
    owner, tid = market(client, db_session_factory)
    approved_vendor(client, owner, tid)
    r = client.get(f"{API}/tenants/{tid}/vendors/statements.pdf", headers=owner)
    assert is_pdf(r), r.text[:200]
    assert client.get(f"{API}/tenants/{tid}/vendors/statements.pdf", params={"from": "2026-13-45"}, headers=owner).status_code == 422
