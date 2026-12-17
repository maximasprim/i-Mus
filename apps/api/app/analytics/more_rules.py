"""Pure rules for the extra reports: margin, repeat customers, turnover, speed, suppliers, reconciliation.
No database here. Every ratio is None (shown as "no data") rather than 0 or a made-up number when nothing is behind it."""

from datetime import date


def pct(part: int, whole: int) -> float | None:
    """Percent with one decimal; None when there is no whole to compare with."""
    if whole <= 0:
        return None
    return round(part * 100 / whole, 1)


def margin_rows(items: list[dict]) -> dict:
    """items: {name, units, revenue_minor, unit_cost_minor|None}. Only products with a cost price get a margin;
    the rest are counted so nobody reads a total as covering everything."""
    rows, with_cost_rev, with_cost_profit, without = [], 0, 0, 0
    for i in items:
        cost = i.get("unit_cost_minor")
        if cost is None:
            without += 1
            rows.append({**i, "cost_minor": None, "profit_minor": None, "margin_pct": None})
            continue
        total_cost = cost * i["units"]
        profit = i["revenue_minor"] - total_cost
        with_cost_rev += i["revenue_minor"]
        with_cost_profit += profit
        rows.append({**i, "cost_minor": total_cost, "profit_minor": profit, "margin_pct": pct(profit, i["revenue_minor"])})
    rows.sort(key=lambda r: (r["profit_minor"] is None, -(r["profit_minor"] or 0), r["name"]))
    return {"rows": rows, "revenue_with_cost_minor": with_cost_rev, "profit_minor": with_cost_profit,
            "margin_pct": pct(with_cost_profit, with_cost_rev), "products_without_cost": without}


def customer_stats(orders: list[tuple[str, int]]) -> dict:
    """orders: (customer key, order total) for orders paid in the period. The key is the customer record, else the phone number.
    Lifetime value here is what these customers have spent in the period, per customer, plus a simple estimate
    (average order value x average orders per customer). It is a description of the past, not a prediction."""
    per: dict[str, list[int]] = {}
    for key, total in orders:
        per.setdefault(key, []).append(total)
    customers = len(per)
    n_orders = len(orders)
    revenue = sum(t for _, t in orders)
    repeat = sum(1 for v in per.values() if len(v) > 1)
    aov = revenue // n_orders if n_orders else None
    per_customer = n_orders / customers if customers else None
    return {
        "orders": n_orders, "customers": customers, "repeat_customers": repeat, "repeat_rate_pct": pct(repeat, customers),
        "average_order_minor": aov, "orders_per_customer": round(per_customer, 2) if per_customer else None,
        "spend_per_customer_minor": revenue // customers if customers else None,
        "lifetime_value_estimate_minor": round(aov * per_customer) if aov is not None and per_customer else None,
        "top_customers": sorted(({"customer": k, "orders": len(v), "spent_minor": sum(v)} for k, v in per.items()), key=lambda r: (-r["spent_minor"], r["customer"]))[:10],
    }


def turnover(units_sold: int, on_hand_now: int, days: int) -> dict:
    """Stock turnover from units sold in the period against stock on the shelf now. A rough measure: it uses today's stock,
    not an average over the period."""
    if on_hand_now <= 0:
        return {"turnover": None, "days_of_cover": None}
    return {
        "turnover": round(units_sold / on_hand_now, 2),
        "days_of_cover": round(on_hand_now / (units_sold / days), 1) if units_sold > 0 and days > 0 else None,
    }


def spread(seconds: list[float]) -> dict:
    """Count, average, median and 90th percentile of durations, in hours (one decimal). Empty gives None."""
    if not seconds:
        return {"count": 0, "average_hours": None, "median_hours": None, "p90_hours": None}
    s = sorted(seconds)
    n = len(s)
    median = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    p90 = s[min(n - 1, int(0.9 * n))] if n > 1 else s[0]
    h = lambda x: round(x / 3600, 1)  # noqa: E731
    return {"count": n, "average_hours": h(sum(s) / n), "median_hours": h(median), "p90_hours": h(p90)}


def supplier_row(name: str, orders: list[dict]) -> dict:
    """orders: {status, total_cost_minor, expected_date|None, closed_on|None, ordered, received} per purchase order.
    On time = fully received on or before the expected date; only orders with a date and a finish are judged."""
    judged = [o for o in orders if o.get("expected_date") and o.get("closed_on")]
    on_time = sum(1 for o in judged if o["closed_on"] <= o["expected_date"])
    ordered = sum(o["ordered"] for o in orders if o["status"] != "draft")
    received = sum(o["received"] for o in orders if o["status"] != "draft")
    return {
        "supplier": name, "orders": len(orders), "spend_minor": sum(o["total_cost_minor"] for o in orders if o["status"] not in ("draft", "cancelled")),
        "judged_for_timing": len(judged), "on_time_pct": pct(on_time, len(judged)),
        "units_ordered": ordered, "units_received": received, "fill_rate_pct": pct(received, ordered),
    }


def reconciliation(ledger_sales: int, ledger_refunds: int, succeeded_payments: int, review_count: int, review_minor: int,
                   unrecorded: list[dict], mismatched: list[dict]) -> dict:
    """Does the money record agree with the payment attempts? difference = confirmed payments minus ledger sales (0 is good).
    Payments confirmed in the range but whose sale was recorded in another range show up as a difference: the range edges
    are the usual cause, which is why the lists below it matter more than the single number."""
    difference = succeeded_payments - ledger_sales
    return {
        "ledger_sales_minor": ledger_sales, "ledger_refunds_minor": ledger_refunds, "confirmed_payments_minor": succeeded_payments,
        "difference_minor": difference, "needs_review_count": review_count, "needs_review_minor": review_minor,
        "paid_orders_without_sale_entry": unrecorded, "sale_entry_differs_from_order_total": mismatched,
        "agrees": difference == 0 and not unrecorded and not mismatched and review_count == 0,
    }


def micros_to_usd(micros: int) -> float:
    return round(micros / 1_000_000, 4)


def in_range(d: date | None, start: date, end: date) -> bool:
    return d is not None and start <= d <= end
