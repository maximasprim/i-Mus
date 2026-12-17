"""Category, margin, customer, refund, reconciliation, tax, fulfilment, turnover, supplier and cost reports.
Written without a database to run them on (see docs/status.md)."""
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.db import utcnow
from app.orders.models import Order, OrderEvent
from app.payments.models import PaymentAttempt
from tests.conftest import API, make_tenant, signup
from tests.test_analytics import ledger, place, shop, today_noon


def rep(client, owner, tid, name, **params):
    return client.get(f"{API}/tenants/{tid}/analytics/report/{name}", params=params, headers=owner)


def paid(client, factory, tid, qty=1, phone="0712345678", amount=None, when=None, ref=None):
    o = place(client, qty=qty, phone=phone)
    ledger(factory, tid, o["order_number"], "sale", amount if amount is not None else 15000 * qty, when or today_noon(), ref or uuid.uuid4().hex[:10].upper())
    return o


def test_every_report_answers_and_unknown_is_404(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    for name in ("by-category", "margins", "customers", "refunds", "reconciliation", "tax", "fulfilment", "turnover", "suppliers", "costs"):
        assert rep(client, owner, tid, name).status_code == 200, name
    assert rep(client, owner, tid, "nope").status_code == 404
    assert rep(client, owner, tid, "tax", **{"from": "2026-13-01"}).status_code == 422


def test_category_revenue_has_an_uncategorised_bucket(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    paid(client, db_session_factory, tid, qty=2)
    r = rep(client, owner, tid, "by-category").json()
    assert r["total_minor"] == 30000 and r["items"][0]["category"] == "No category" and r["items"][0]["share_pct"] == 100.0


def test_margin_uses_cost_price_and_says_what_is_missing(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    paid(client, db_session_factory, tid, qty=2)
    assert rep(client, owner, tid, "margins").json()["products_without_cost"] == 1
    pid = client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"][0]["id"]
    assert client.patch(f"{API}/tenants/{tid}/products/{pid}", json={"cost_price_minor": 9000}, headers=owner).status_code == 200
    m = rep(client, owner, tid, "margins").json()
    assert m["profit_minor"] == 30000 - 18000 and m["margin_pct"] == 40.0 and m["products_without_cost"] == 0


def test_repeat_customers_are_counted_by_phone_and_not_exposed(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    paid(client, db_session_factory, tid, phone="0712345678")
    paid(client, db_session_factory, tid, phone="0712345678")
    paid(client, db_session_factory, tid, phone="0722000111")
    r = rep(client, owner, tid, "customers").json()
    assert (r["customers"], r["repeat_customers"], r["repeat_rate_pct"]) == (2, 1, 50.0)
    assert "0712345678" not in str(r) and r["average_order_minor"] == 15000


def test_refund_report(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    o = paid(client, db_session_factory, tid, amount=20000)
    ledger(db_session_factory, tid, o["order_number"], "refund", -5000, today_noon(), "RRR0000001")
    r = rep(client, owner, tid, "refunds").json()
    assert (r["refunds"], r["refunded_minor"], r["sales_minor"], r["refund_rate_pct"]) == (1, 5000, 20000, 25.0)


def test_reconciliation_flags_unrecorded_mismatched_and_review(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    good = paid(client, db_session_factory, tid)
    assert rep(client, owner, tid, "reconciliation").json()["paid_orders_without_sale_entry"] == []
    odd = place(client)
    with db_session_factory() as db:
        o = db.scalar(select(Order).where(Order.tenant_id == uuid.UUID(tid), Order.number == odd["order_number"]))
        o.status = "paid"
        db.add(PaymentAttempt(tenant_id=o.tenant_id, order_id=o.id, phone="254712345678", amount_minor=100, currency="KES", status="needs_review"))
        db.commit()
    r = rep(client, owner, tid, "reconciliation").json()
    assert [x["order"] for x in r["paid_orders_without_sale_entry"]] == [odd["order_number"]]
    assert r["needs_review_count"] == 1 and r["agrees"] is False
    other = paid(client, db_session_factory, tid, amount=999)  # ledger differs from the order total
    assert [x["order"] for x in rep(client, owner, tid, "reconciliation").json()["sale_entry_differs_from_order_total"]] == [other["order_number"]]
    assert good["order_number"] != other["order_number"]


def test_tax_summary(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    paid(client, db_session_factory, tid)
    t = rep(client, owner, tid, "tax").json()
    assert t["orders"] == 1 and t["total_minor"] >= t["taxable_sales_minor"] > 0


def test_fulfilment_hours(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    o = paid(client, db_session_factory, tid)
    base = utcnow() - timedelta(hours=10)
    with db_session_factory() as db:
        oid = db.scalar(select(Order.id).where(Order.tenant_id == uuid.UUID(tid), Order.number == o["order_number"]))
        for status, hours in (("paid", 0), ("dispatched", 4), ("delivered", 10)):
            db.add(OrderEvent(tenant_id=uuid.UUID(tid), order_id=oid, from_status=None, to_status=status, created_at=base + timedelta(hours=hours)))
        db.commit()
    f = rep(client, owner, tid, "fulfilment").json()
    assert f["paid_to_dispatched"]["median_hours"] == 4.0 and f["dispatched_to_delivered"]["median_hours"] == 6.0 and f["delivered_pct"] == 100.0


def test_turnover_and_csv(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    pid = client.get(f"{API}/tenants/{tid}/products", headers=owner).json()["items"][0]["id"]
    client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": pid, "delta": 10}, headers=owner)
    paid(client, db_session_factory, tid, qty=2)
    items = rep(client, owner, tid, "turnover").json()["items"]
    assert items and items[0]["units_sold"] == 2
    c = client.get(f"{API}/tenants/{tid}/analytics/report-csv/turnover", headers=owner)
    assert c.status_code == 200 and c.headers["content-type"].startswith("text/csv") and "units_sold" in c.text
    assert client.get(f"{API}/tenants/{tid}/analytics/report-csv/tax", headers=owner).status_code == 404  # tax has no table form


def test_costs_report_shows_ai_usage(client, db_session_factory):
    from app.ai.models import AIUsage

    owner, tid = shop(client, db_session_factory)
    with db_session_factory() as db:
        db.add(AIUsage(tenant_id=uuid.UUID(tid), feature="listing", model="m", input_tokens=100, output_tokens=50, cost_micros=2_000_000, status="ok"))
        db.commit()
    c = rep(client, owner, tid, "costs").json()
    assert c["ai"]["calls"] == 1 and c["ai"]["estimated_cost_usd"] == 2.0 and c["ai"]["by_feature"][0]["feature"] == "listing"


def test_reports_stay_inside_the_shop_and_need_permission(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    paid(client, db_session_factory, tid)
    rival = signup(client, "rival@example.com")
    rtid = make_tenant(client, rival, "rival")
    assert rep(client, rival, tid, "tax").status_code == 404
    assert rep(client, rival, rtid, "tax").json()["orders"] == 0
