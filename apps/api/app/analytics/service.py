import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import forecast_rules, rules
from app.catalog.models import Product
from app.inventory.models import InventoryBalance
from app.orders.models import OrderItem
from app.payments.models import LedgerEntry
from app.variants import rules as variant_rules
from app.variants.models import ProductVariant


def ledger_series(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> list[dict]:
    lo, hi = rules.utc_bounds(start, end)
    rows = db.execute(
        select(LedgerEntry.created_at, LedgerEntry.amount_minor).where(
            LedgerEntry.tenant_id == tenant_id, LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi
        )
    ).all()
    return rules.daily_series(start, end, [(ts, amt) for ts, amt in rows])


def sales_report(db: Session, tenant_id: uuid.UUID, start: date, end: date) -> dict:
    series = ledger_series(db, tenant_id, start, end)
    current = rules.totals(series)
    p_start, p_end = rules.previous_range(start, end)
    previous = rules.totals(ledger_series(db, tenant_id, p_start, p_end))
    return {
        "from": start.isoformat(), "to": end.isoformat(), "currency": "KES", "totals": current, "previous": previous,
        "growth_net_pct": rules.growth_pct(current["net_minor"], previous["net_minor"]), "daily": series,
    }


def top_products(db: Session, tenant_id: uuid.UUID, start: date, end: date, limit: int) -> list[dict]:
    """Products on orders that were paid in the range (by the ledger's sale entry), best revenue first.
    Refunds are not netted per product."""
    lo, hi = rules.utc_bounds(start, end)
    paid_orders = select(LedgerEntry.order_id).where(
        LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi
    )
    rows = db.execute(
        select(OrderItem.product_id, func.max(OrderItem.product_name), func.sum(OrderItem.quantity), func.sum(OrderItem.line_total_minor))
        .where(OrderItem.tenant_id == tenant_id, OrderItem.order_id.in_(paid_orders))
        .group_by(OrderItem.product_id)
        .order_by(func.sum(OrderItem.line_total_minor).desc(), OrderItem.product_id)
        .limit(limit)
    ).all()
    return [{"product_id": str(pid), "name": name, "units": int(units), "revenue_minor": int(rev)} for pid, name, units, rev in rows]


def stock_alerts(db: Session, tenant_id: uuid.UUID, threshold: int) -> list[dict]:
    """Stock-tracked products (and their active variants) with `available` at or below the threshold, lowest first."""
    avail: dict[tuple, int] = {}
    for pid, vid, n in db.execute(
        select(InventoryBalance.product_id, InventoryBalance.variant_id, func.sum(InventoryBalance.on_hand - InventoryBalance.reserved))
        .where(InventoryBalance.tenant_id == tenant_id).group_by(InventoryBalance.product_id, InventoryBalance.variant_id)
    ):
        avail[(pid, vid)] = int(n)
    products = db.scalars(select(Product).where(Product.tenant_id == tenant_id, Product.track_inventory.is_(True), Product.status != "archived")).all()
    variants: dict[uuid.UUID, list[ProductVariant]] = {}
    if products:
        for v in db.scalars(select(ProductVariant).where(ProductVariant.tenant_id == tenant_id, ProductVariant.is_active.is_(True))):
            variants.setdefault(v.product_id, []).append(v)
    out: list[dict] = []
    for p in products:
        targets = [(v.id, variant_rules.label(v.options)) for v in variants.get(p.id, [])] or [(None, None)]
        for vid, label in targets:
            n = avail.get((p.id, vid), 0)
            if n <= threshold:
                out.append({"product_id": str(p.id), "variant_id": str(vid) if vid else None, "name": p.name, "variant_label": label, "available": n})
    return sorted(out, key=lambda r: (r["available"], r["name"], r["variant_label"] or ""))


WINDOW_DAYS = 90
FORECAST_PRODUCTS = 8


def forecast_report(db: Session, tenant_id: uuid.UUID, horizon: int, today: date) -> dict:
    """Forecast of sales (KES) and units for the next `horizon` days, plus the best-selling products. Uses paid sales
    from the money record up to and including yesterday (today is unfinished). Says so when there is too little data."""
    yesterday = today - timedelta(days=1)
    first_ts = db.scalar(select(func.min(LedgerEntry.created_at)).where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale"))
    if first_ts is None:
        empty = forecast_rules.forecast([], horizon, today)
        return {"as_of": today.isoformat(), "currency": "KES", "revenue": empty, "units": empty, "products": []}
    first = max(rules.day_of(first_ts), yesterday - timedelta(days=WINDOW_DAYS - 1))
    lo, hi = rules.utc_bounds(first, yesterday)
    rows = db.execute(
        select(LedgerEntry.created_at, OrderItem.product_id, OrderItem.product_name, OrderItem.quantity, OrderItem.line_total_minor)
        .join(OrderItem, (OrderItem.tenant_id == LedgerEntry.tenant_id) & (OrderItem.order_id == LedgerEntry.order_id))
        .where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "sale", LedgerEntry.created_at >= lo, LedgerEntry.created_at < hi)
    ).all()
    revenue: dict[date, float] = {}
    units: dict[date, float] = {}
    per_product: dict[uuid.UUID, tuple[str, dict[date, float]]] = {}
    for ts, pid, name, qty, line in rows:
        d = rules.day_of(ts)
        revenue[d] = revenue.get(d, 0) + line
        units[d] = units.get(d, 0) + qty
        by_day = per_product.setdefault(pid, (name, {}))[1]
        by_day[d] = by_day.get(d, 0) + qty
    out = []
    ranked = sorted(per_product.items(), key=lambda kv: (-sum(kv[1][1].values()), kv[1][0]))[:FORECAST_PRODUCTS]
    for pid, (name, by_day) in ranked:
        out.append({"product_id": str(pid), "name": name, "units_in_period": int(sum(by_day.values())),
                    "forecast": forecast_rules.forecast(forecast_rules.dense(by_day, first, yesterday), horizon, today)})
    return {
        "as_of": today.isoformat(), "currency": "KES", "period": {"from": first.isoformat(), "to": yesterday.isoformat()},
        "revenue": {**forecast_rules.forecast(forecast_rules.dense(revenue, first, yesterday), horizon, today), "unit": "minor", "basis": "product sales before discounts, tax and delivery"},
        "units": forecast_rules.forecast(forecast_rules.dense(units, first, yesterday), horizon, today),
        "products": out,
    }
