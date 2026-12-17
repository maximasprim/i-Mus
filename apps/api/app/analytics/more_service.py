"""Extra reports. Everything is read-only and scoped to one shop. 'Paid in the range' always means the money record
(ledger) has a sale entry in the range, the same basis as the sales and best-seller reports."""
import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import more_rules as mr
from app.analytics import rules
from app.billing.models import Invoice, Plan, Subscription
from app.ai.models import AIUsage
from app.catalog.models import Category, Product
from app.inventory.models import InventoryBalance
from app.orders.models import Order, OrderEvent, OrderItem
from app.payments.models import LedgerEntry, PaymentAttempt
from app.purchasing.models import PurchaseOrder, PurchaseOrderLine, Supplier

SOLD = ("paid", "confirmed", "processing", "ready_for_dispatch", "dispatched", "delivered")
LIST_CAP = 50


def _days(start: date, end: date) -> int:
    return (end - start).days + 1


def _paid_orders(tenant_id: uuid.UUID, start: date, end: date):
    lo, hi = rules.utc_bounds(start, end)
    return select(LedgerEntry.order_id).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi)


def _sold_lines(db: Session, tenant_id: uuid.UUID, start: date, end: date):
    return db.execute(
        select(OrderItem.product_id, func.max(OrderItem.product_name), func.sum(OrderItem.quantity), func.sum(OrderItem.line_total_minor))
        .where(OrderItem.tenant_id == tenant_id, OrderItem.order_id.in_(_paid_orders(tenant_id, start, end)))
        .group_by(OrderItem.product_id)
    ).all()


def by_category(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    """Revenue by each product's own category (not rolled up into parents). Product-line revenue, before discounts, tax and delivery."""
    lines = _sold_lines(db, tenant_id, start, end)
    cat_of = dict(db.execute(select(Product.id, Product.category_id).where(Product.tenant_id == tenant_id)).all())
    names = dict(db.execute(select(Category.id, Category.name).where(Category.tenant_id == tenant_id)).all())
    acc: dict[str, dict] = {}
    for pid, _name, units, rev in lines:
        cid = cat_of.get(pid)
        label = names.get(cid, "No category") if cid else "No category"
        row = acc.setdefault(label, {"category": label, "units": 0, "revenue_minor": 0})
        row["units"] += int(units)
        row["revenue_minor"] += int(rev)
    total = sum(r["revenue_minor"] for r in acc.values())
    items = sorted(acc.values(), key=lambda r: (-r["revenue_minor"], r["category"]))
    for r in items:
        r["share_pct"] = mr.pct(r["revenue_minor"], total)
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES", "total_minor": total, "items": items}


def margins(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    """Gross margin = revenue minus today's cost price x units. Cost is the price now, not the price at the time of sale."""
    lines = _sold_lines(db, tenant_id, start, end)
    cost = dict(db.execute(select(Product.id, Product.cost_price_minor).where(Product.tenant_id == tenant_id)).all())
    items = [{"product_id": str(pid), "name": name, "units": int(u), "revenue_minor": int(rev), "unit_cost_minor": cost.get(pid)} for pid, name, u, rev in lines]
    out = mr.margin_rows(items)
    out["rows"] = out["rows"][:LIST_CAP]
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES",
            "note": "Uses each product's cost price as it is today. Products without a cost price are left out of the margin.", **out}


def customers(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    rows = db.execute(select(Order.customer_id, Order.customer_phone, Order.customer_name, Order.total_minor).where(Order.tenant_id == tenant_id, Order.id.in_(_paid_orders(tenant_id, start, end)))).all()
    names: dict[str, str] = {}
    pairs = []
    for cid, phone, name, total in rows:
        key = str(cid) if cid else phone
        names.setdefault(key, name)
        pairs.append((key, int(total)))
    out = mr.customer_stats(pairs)
    for t in out["top_customers"]:
        t["customer"] = names.get(t["customer"], "Customer")  # a name, never the raw phone number
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES",
            "note": "Counts only orders paid in this range, so a customer who bought before the range is not counted as returning. Lifetime value is an estimate from this range, not a forecast.", **out}


def refunds(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    lo, hi = rules.utc_bounds(start, end)
    sales = int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi)) or 0)
    n, amt = db.execute(select(func.count(), func.coalesce(func.sum(-LedgerEntry.amount_minor), 0)).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "refund", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi)).one()
    states = dict(db.execute(
        select(OrderEvent.to_status, func.count(func.distinct(OrderEvent.order_id))).where(OrderEvent.tenant_id == tenant_id, OrderEvent.created_at >= lo, OrderEvent.created_at < hi,
                                                                                       OrderEvent.to_status.in_(("return_requested", "returned", "cancelled"))).group_by(OrderEvent.to_status)
    ).all())
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES", "refunds": int(n), "refunded_minor": int(amt), "sales_minor": sales,
            "refund_rate_pct": mr.pct(int(amt), sales), "orders_return_requested": int(states.get("return_requested", 0)),
            "orders_returned": int(states.get("returned", 0)), "orders_cancelled": int(states.get("cancelled", 0)),
            "note": "Refunds are the ones recorded in this range, which may be for sales made earlier."}


def reconcile(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    lo, hi = rules.utc_bounds(start, end)
    ledger = db.execute(select(LedgerEntry.kind, func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi).group_by(LedgerEntry.kind)).all()
    by_kind = {k: int(v) for k, v in ledger}
    confirmed = int(db.scalar(select(func.coalesce(func.sum(PaymentAttempt.amount_minor), 0)).where(PaymentAttempt.tenant_id == tenant_id, PaymentAttempt.status == "succeeded", PaymentAttempt.updated_at >= lo, PaymentAttempt.updated_at < hi)) or 0)
    rc, rm = db.execute(select(func.count(), func.coalesce(func.sum(PaymentAttempt.amount_minor), 0)).where(PaymentAttempt.tenant_id == tenant_id, PaymentAttempt.status == "needs_review")).one()
    have_sale = select(LedgerEntry.order_id).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale")
    missing = db.execute(select(Order.number, Order.total_minor, Order.status).where(Order.tenant_id == tenant_id, Order.status.in_(SOLD), Order.id.not_in(have_sale)).order_by(Order.number).limit(LIST_CAP)).all()
    differs = db.execute(select(Order.number, Order.total_minor, LedgerEntry.amount_minor).join(LedgerEntry, (LedgerEntry.tenant_id == Order.tenant_id) & (LedgerEntry.order_id == Order.id))
                         .where(Order.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.amount_minor != Order.total_minor).order_by(Order.number).limit(LIST_CAP)).all()
    out = mr.reconciliation(by_kind.get("sale", 0), -by_kind.get("refund", 0), confirmed, int(rc), int(rm),
                            [{"order": n, "total_minor": int(t), "status": s} for n, t, s in missing],
                            [{"order": n, "order_total_minor": int(t), "ledger_minor": int(a)} for n, t, a in differs])
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES",
            "note": "Compares M-Pesa payments confirmed in the range with sales recorded in the money record. 'Needs review' counts every payment waiting for a person, whatever its date. This does not read your M-Pesa statement.", **out}


def tax(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    rows = db.execute(select(func.count(), func.coalesce(func.sum(Order.subtotal_minor - Order.discount_minor), 0), func.coalesce(func.sum(Order.tax_minor), 0), func.coalesce(func.sum(Order.delivery_fee_minor), 0), func.coalesce(func.sum(Order.total_minor), 0))
                      .where(Order.tenant_id == tenant_id, Order.id.in_(_paid_orders(tenant_id, start, end)))).one()
    n, net, tx, deliv, total = (int(x) for x in rows)
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES", "orders": n, "taxable_sales_minor": net, "tax_collected_minor": tx, "delivery_fees_minor": deliv, "total_minor": total,
            "note": "Tax as charged on orders paid in the range. It is not reduced for refunds and is not a filed return: check it with your accountant before using it for KRA."}


def fulfilment(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    """Hours from paid to dispatched, and dispatched to delivered, for orders paid in the range (first time each state was reached)."""
    ids = _paid_orders(tenant_id, start, end)
    first: dict[tuple[uuid.UUID, str], object] = {}
    for oid, to, at in db.execute(select(OrderEvent.order_id, OrderEvent.to_status, OrderEvent.created_at).where(OrderEvent.tenant_id == tenant_id, OrderEvent.order_id.in_(ids)).order_by(OrderEvent.created_at)):
        first.setdefault((oid, to), at)
    secs = lambda a, b: (b - a).total_seconds()  # noqa: E731
    orders = {o for o, _ in first}
    pay_to_ship, ship_to_deliver = [], []
    for o in orders:
        p, d, v = first.get((o, "paid")), first.get((o, "dispatched")), first.get((o, "delivered"))
        if p and d and secs(p, d) >= 0:
            pay_to_ship.append(secs(p, d))
        if d and v and secs(d, v) >= 0:
            ship_to_deliver.append(secs(d, v))
    total = len(orders)
    return {"from": start.isoformat(), "to": end.isoformat(), "orders_paid": total, "paid_to_dispatched": mr.spread(pay_to_ship), "dispatched_to_delivered": mr.spread(ship_to_deliver),
            "dispatched_pct": mr.pct(len(pay_to_ship), total), "delivered_pct": mr.pct(len(ship_to_deliver), total)}


def turnover(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    sold = {pid: (name, int(u)) for pid, name, u, _ in _sold_lines(db, tenant_id, start, end)}
    on_hand: dict[uuid.UUID, int] = {}
    for pid, n in db.execute(select(InventoryBalance.product_id, func.sum(InventoryBalance.on_hand)).where(InventoryBalance.tenant_id == tenant_id).group_by(InventoryBalance.product_id)):
        on_hand[pid] = int(n)
    names = dict(db.execute(select(Product.id, Product.name).where(Product.tenant_id == tenant_id, Product.track_inventory.is_(True))).all())
    days = _days(start, end)
    rows = []
    for pid, name in names.items():
        units = sold.get(pid, ("", 0))[1]
        stock = on_hand.get(pid, 0)
        rows.append({"product_id": str(pid), "name": name, "units_sold": units, "on_hand": stock, **mr.turnover(units, stock, days)})
    rows.sort(key=lambda r: (r["turnover"] is None, -(r["turnover"] or 0), r["name"]))
    total_units, total_stock = sum(r["units_sold"] for r in rows), sum(r["on_hand"] for r in rows)
    return {"from": start.isoformat(), "to": end.isoformat(), "days": days, "overall": mr.turnover(total_units, total_stock, days), "items": rows[:LIST_CAP],
            "note": "Units sold in the range against stock on the shelf now (not an average over the range). Only products whose stock is tracked."}


def suppliers(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    """Purchase orders placed (ordered) in the range, per supplier."""
    lo, hi = rules.utc_bounds(start, end)
    pos = db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.created_at >= lo, PurchaseOrder.created_at < hi)).all()
    lines: dict[uuid.UUID, tuple[int, int]] = {}
    if pos:
        for poid, q, rcv in db.execute(select(PurchaseOrderLine.purchase_order_id, func.sum(PurchaseOrderLine.quantity), func.sum(PurchaseOrderLine.received)).where(PurchaseOrderLine.tenant_id == tenant_id, PurchaseOrderLine.purchase_order_id.in_([p.id for p in pos])).group_by(PurchaseOrderLine.purchase_order_id)):
            lines[poid] = (int(q), int(rcv))
    names = dict(db.execute(select(Supplier.id, Supplier.name).where(Supplier.tenant_id == tenant_id)).all())
    grouped: dict[uuid.UUID, list[dict]] = {}
    for p in pos:
        q, rcv = lines.get(p.id, (0, 0))
        grouped.setdefault(p.supplier_id, []).append({"status": p.status, "total_cost_minor": p.total_cost_minor, "expected_date": p.expected_date,
                                                      "closed_on": rules.day_of(p.closed_at) if p.closed_at and p.status in ("received", "closed") else None, "ordered": q, "received": rcv})
    items = sorted((mr.supplier_row(names.get(sid, "Removed supplier"), o) for sid, o in grouped.items()), key=lambda r: (-r["spend_minor"], r["supplier"]))
    return {"from": start.isoformat(), "to": end.isoformat(), "currency": "KES", "items": items,
            "note": "Purchase orders created in the range. On time = fully received on or before the expected date, judged only where both exist."}


def costs(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    """What this shop paid the platform for its plan, and its AI use. AI cost is an estimate in US dollars."""
    lo, hi = rules.utc_bounds(start, end)
    inv = db.execute(select(func.count(), func.coalesce(func.sum(Invoice.amount_minor), 0)).where(Invoice.tenant_id == tenant_id, Invoice.status == "paid", Invoice.paid_at >= lo, Invoice.paid_at < hi)).one()
    sub = db.execute(select(Plan.name, Subscription.status, Subscription.current_period_end).join(Plan, Plan.id == Subscription.plan_id).where(Subscription.tenant_id == tenant_id)).first()
    ai = db.execute(select(AIUsage.feature, func.count(), func.coalesce(func.sum(AIUsage.input_tokens), 0), func.coalesce(func.sum(AIUsage.output_tokens), 0), func.coalesce(func.sum(AIUsage.cost_micros), 0))
                    .where(AIUsage.tenant_id == tenant_id, AIUsage.created_at >= lo, AIUsage.created_at < hi).group_by(AIUsage.feature)).all()
    features = sorted(({"feature": f, "calls": int(c), "input_tokens": int(i), "output_tokens": int(o), "estimated_cost_usd": mr.micros_to_usd(int(m))} for f, c, i, o, m in ai), key=lambda r: (-r["estimated_cost_usd"], r["feature"]))
    return {"from": start.isoformat(), "to": end.isoformat(),
            "plan": {"name": sub[0], "status": sub[1], "paid_until": sub[2].isoformat() if sub[2] else None} if sub else None,
            "subscription_paid": {"invoices": int(inv[0]), "amount_minor": int(inv[1]), "currency": "KES"},
            "ai": {"calls": sum(f["calls"] for f in features), "estimated_cost_usd": round(sum(f["estimated_cost_usd"] for f in features), 4), "by_feature": features},
            "note": "AI cost is an estimate from the token prices the platform has set, in US dollars, and may differ from the provider's bill."}
