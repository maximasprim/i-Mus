"""Sales, top-product and stock reports. Written without being able to run them (see docs/status.md).

Ledger rows are inserted directly (with chosen dates) instead of driving a full M-Pesa flow in each test.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.analytics import rules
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


def shop(client, factory, slug="farm"):
    owner = signup(client, f"owner-{slug}@example.com")
    tid = make_tenant(client, owner, slug)
    make_product(client, owner, tid, "tomatoes", status="published")  # KES 150
    publish_tenant(factory, tid)
    return owner, tid


def place(client, slug="farm", qty=1, phone="0712345678"):
    r = client.post(f"{API}/storefront/checkout", headers=host(slug), json={
        "items": [{"product_slug": "tomatoes", "quantity": qty}], "customer_name": "W", "customer_phone": phone, "delivery": {"method": "pickup"},
    })
    assert r.status_code == 201, r.text
    return r.json()


def ledger(factory, tid, number, kind, amount, when, ref):
    from sqlalchemy import select

    from app.orders.models import Order
    from app.payments.models import LedgerEntry

    with factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid), Order.number == number))
        db.add(LedgerEntry(tenant_id=o.tenant_id, order_id=o.id, kind=kind, amount_minor=amount, currency="KES", reference=ref, created_at=when))
        db.commit()


def today_noon():
    d = rules.day_of(utcnow())
    return datetime(d.year, d.month, d.day, 9, 0, tzinfo=timezone.utc)  # noon in Nairobi


def get(client, owner, tid, path, **params):
    return client.get(f"{API}/tenants/{tid}/analytics/{path}", params=params, headers=owner)


def test_sales_report_nets_refunds_and_fills_days(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    a, b = place(client, qty=2), place(client, qty=1, phone="0722000111")
    ledger(db_session_factory, tid, a["order_number"], "sale", 30000, today_noon(), "AAA0000001")
    ledger(db_session_factory, tid, b["order_number"], "sale", 15000, today_noon() - timedelta(days=2), "AAA0000002")
    ledger(db_session_factory, tid, a["order_number"], "refund", -5000, today_noon(), "RRR0000001")
    r = get(client, owner, tid, "sales")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["daily"]) == 30
    assert body["totals"] == {"sales": 2, "sales_minor": 45000, "refunds_minor": 5000, "net_minor": 40000, "average_sale_minor": 22500}
    assert body["daily"][-1]["net_minor"] == 25000
    assert body["growth_net_pct"] is None  # nothing in the previous 30 days


def test_growth_against_previous_period(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    a, b = place(client), place(client, phone="0722000111")
    ledger(db_session_factory, tid, a["order_number"], "sale", 10000, today_noon(), "AAA0000001")
    ledger(db_session_factory, tid, b["order_number"], "sale", 20000, today_noon() - timedelta(days=40), "AAA0000002")
    body = get(client, owner, tid, "sales").json()
    assert body["previous"]["net_minor"] == 20000 and body["growth_net_pct"] == -50.0


def test_bad_ranges_are_422(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    for params in ({"from": "nope"}, {"from": "2026-10-10", "to": "2026-10-01"}, {"from": "2020-01-01"}):
        assert get(client, owner, tid, "sales", **params).status_code == 422, params


def test_unpaid_orders_do_not_count(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    place(client)
    assert get(client, owner, tid, "sales").json()["totals"]["sales"] == 0


def test_top_products(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    a = place(client, qty=3)
    place(client, qty=9, phone="0722000111")  # never paid
    ledger(db_session_factory, tid, a["order_number"], "sale", 45000, today_noon(), "AAA0000001")
    items = get(client, owner, tid, "top-products").json()["items"]
    assert len(items) == 1 and items[0]["units"] == 3 and items[0]["revenue_minor"] == 45000


def test_csv_exports_and_formula_safety(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    a = place(client, qty=1)
    ledger(db_session_factory, tid, a["order_number"], "sale", 15000, today_noon(), "AAA0000001")
    r = get(client, owner, tid, "sales.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["x-content-type-options"] == "nosniff" and "attachment" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0] == "date,sales,sales_kes,refunds_kes,net_kes" and len(lines) == 31
    assert lines[-1].endswith(",1,150.00,0.00,150.00")
    # a product named like a formula is neutralised in the export
    from sqlalchemy import select

    from app.orders.models import OrderItem

    with db_session_factory() as db:
        for it in db.scalars(select(OrderItem).where(OrderItem.tenant_id == uuid.UUID(tid))):
            it.product_name = "=HYPERLINK(\"http://evil\")"
        db.commit()
    assert "'=HYPERLINK" in get(client, owner, tid, "top-products.csv").text


def test_stock_alerts_include_variants_and_untracked_are_ignored(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    other = make_product(client, owner, tid, "untracked", status="published")
    pid = client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"]
    tomatoes = next(p for p in pid if p["slug"] == "tomatoes")
    low = client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": tomatoes["id"], "delta": 2}, headers=owner)
    assert low.status_code == 200
    items = get(client, owner, tid, "stock-alerts", threshold=5).json()["items"]
    assert [i["name"] for i in items] == [tomatoes["name"]] and items[0]["available"] == 2
    assert other["id"] not in {i["product_id"] for i in items}
    assert get(client, owner, tid, "stock-alerts", threshold=1).json()["items"] == []


def test_stock_alerts_list_unstocked_variants_of_tracked_products(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    p = client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"][0]
    m = client.post(f"{API}/tenants/{tid}/products/{p['id']}/variants", json={"options": {"Size": "M"}}, headers=owner).json()
    l = client.post(f"{API}/tenants/{tid}/products/{p['id']}/variants", json={"options": {"Size": "L"}}, headers=owner).json()
    client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "variant_id": l["id"], "delta": 50}, headers=owner)
    items = get(client, owner, tid, "stock-alerts", threshold=5).json()["items"]
    assert [(i["variant_label"], i["available"]) for i in items] == [("M", 0)]
    assert m["id"] == items[0]["variant_id"]


def test_reports_are_per_shop_and_permissioned(client, db_session_factory):
    from app.iam.permissions import has_permission

    owner, tid = shop(client, db_session_factory)
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert get(client, other, tid, "sales").status_code == 404
    assert has_permission("accountant", "reports:read") and has_permission("analyst", "reports:read")
    assert not has_permission("store_manager", "reports:read") and not has_permission("customer_support", "reports:read")
