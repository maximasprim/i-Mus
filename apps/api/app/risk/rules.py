"""Pure risk-flag rules. Deterministic thresholds plus one simple statistic (median and median absolute deviation) for
unusual order values. A flag only asks a person to look: nothing here blocks a customer, cancels an order, holds a
payment or refunds money. No database and no AI."""

import hashlib
import statistics
from datetime import datetime, timedelta

FAIL_COUNT, FAIL_HOURS = 3, 24            # failed payment attempts by one phone
VELOCITY_COUNT, VELOCITY_HOURS = 5, 24    # orders placed by one phone
VALUE_MIN_HISTORY = 10                    # orders needed before "unusual value" means anything
VALUE_MAD_FACTOR, VALUE_RATIO = 6, 3      # above median + 6 MAD and above 3x the median
REFUND_MIN_COUNT, REFUND_SHARE, REFUND_MIN_SALES, REFUND_DAYS = 3, 0.20, 5, 30
STOCK_DROP_UNITS, STOCK_REPEAT_COUNT, STOCK_DAYS = 20, 5, 7
REVIEW_STATUSES = ("watching", "dismissed", "confirmed")


def subject_key(rule: str, subject: str) -> str:
    """Stable id for a flag; the subject (a phone, a product) is hashed so no personal data sits in review records."""
    return f"{rule}:{hashlib.sha256(subject.encode()).hexdigest()[:16]}"


def mask_phone(phone: str) -> str:
    p = phone or ""
    return f"{p[:4]}•••{p[-3:]}" if len(p) >= 8 else "•••"


def _flag(rule: str, subject: str, title: str, why: str, check: str, count: int, evidence: dict) -> dict:
    return {"rule": rule, "subject_key": subject_key(rule, subject), "title": title, "why": why, "check": check, "count": count, "evidence": evidence}


def _within(ts: datetime, now: datetime, hours: float) -> bool:
    return timedelta(0) <= now - ts <= timedelta(hours=hours)


def payment_failures(attempts: list[dict], now: datetime) -> list[dict]:
    """attempts: {phone, status, at, order_number}."""
    by_phone: dict[str, list[dict]] = {}
    for a in attempts:
        if a["status"] == "failed" and _within(a["at"], now, FAIL_HOURS):
            by_phone.setdefault(a["phone"], []).append(a)
    out = []
    for phone, rows in by_phone.items():
        if len(rows) >= FAIL_COUNT:
            nums = sorted({r["order_number"] for r in rows})
            out.append(_flag(
                "payment_failures", phone, f"Repeated payment failures from {mask_phone(phone)}",
                f"{len(rows)} failed M-Pesa attempts in the last {FAIL_HOURS} hours across {len(nums)} order(s).",
                "Could be a customer with a wrong PIN or low balance, or someone testing stolen numbers. Contact the customer before taking any action.",
                len(rows), {"orders": nums},
            ))
    return out


def order_velocity(orders: list[dict], now: datetime) -> list[dict]:
    """orders: {phone, at, number}."""
    by_phone: dict[str, list[dict]] = {}
    for o in orders:
        if _within(o["at"], now, VELOCITY_HOURS):
            by_phone.setdefault(o["phone"], []).append(o)
    return [
        _flag(
            "order_velocity", phone, f"Many orders from {mask_phone(phone)}",
            f"{len(rows)} orders in the last {VELOCITY_HOURS} hours.",
            "Could be a busy buyer or someone tying up stock. Look at the orders and, if unsure, call the customer.",
            len(rows), {"orders": sorted(r["number"] for r in rows)},
        )
        for phone, rows in by_phone.items() if len(rows) >= VELOCITY_COUNT
    ]


def unusual_values(recent: list[dict], history_totals: list[int]) -> list[dict]:
    """recent: {number, total_minor}; history_totals: the shop's earlier counted order totals."""
    if len(history_totals) < VALUE_MIN_HISTORY:
        return []
    med = statistics.median(history_totals)
    mad = statistics.median([abs(t - med) for t in history_totals])
    limit = max(med + VALUE_MAD_FACTOR * mad, VALUE_RATIO * med)
    return [
        _flag(
            "unusual_value", f"order-{o['number']}", f"Unusually large order #{o['number']}",
            f"The total is much larger than this shop's typical order (typical about KES {med / 100:,.0f}).",
            "Large orders are often legitimate (a wholesale buyer). Confirm stock and delivery details before dispatching.",
            1, {"orders": [o["number"]], "total_kes": round(o["total_minor"] / 100, 2), "typical_kes": round(med / 100, 2)},
        )
        for o in recent if o["total_minor"] > limit
    ]


def refund_pattern(refund_count: int, refund_minor: int, sales_count: int, sales_minor: int) -> list[dict]:
    if refund_count < REFUND_MIN_COUNT or sales_count < REFUND_MIN_SALES or sales_minor <= 0:
        return []
    share = refund_minor / sales_minor
    if share < REFUND_SHARE:
        return []
    return [_flag(
        "refund_pattern", "shop", "Refunds are unusually high",
        f"{refund_count} refunds worth {share:.0%} of sales in the last {REFUND_DAYS} days.",
        "Check the refund reasons and who recorded them. Genuine product problems and mistaken refunds look the same here.",
        refund_count, {"refunds": refund_count, "share_percent": round(share * 100, 1)},
    )]


def inventory_flags(movements: list[dict], negative_available: list[dict], now: datetime) -> list[dict]:
    """movements: {product, delta, kind, actor, at}; negative_available: {product, available}."""
    out = []
    recent = [m for m in movements if m["kind"] == "adjustment" and _within(m["at"], now, STOCK_DAYS * 24)]
    for m in recent:
        if m["delta"] <= -STOCK_DROP_UNITS:
            out.append(_flag(
                "stock_drop", f"{m['product']}:{m['at'].isoformat()}", f"Large stock write-down on {m['product']}",
                f"Stock was reduced by {-m['delta']} units in one adjustment.",
                "Confirm this was a real loss, breakage or count correction, and that the recorded reason is accurate.",
                1, {"product": m["product"], "units": -m["delta"]},
            ))
    by_actor: dict[str, list[dict]] = {}
    for m in recent:
        if m["delta"] < 0 and m.get("actor"):
            by_actor.setdefault(str(m["actor"]), []).append(m)
    for actor, rows in by_actor.items():
        if len(rows) >= STOCK_REPEAT_COUNT:
            out.append(_flag(
                "stock_repeat", actor, "One user has made many stock reductions",
                f"{len(rows)} stock reductions by the same user in the last {STOCK_DAYS} days.",
                "Look at the stock movement history for that user. This is often routine stock-taking.",
                len(rows), {"reductions": len(rows)},
            ))
    for b in negative_available:
        out.append(_flag(
            "negative_stock", b["product"], f"{b['product']} shows less than zero available",
            f"Available stock is {b['available']}, which should not happen.",
            "Recount the item and correct it with a stock adjustment. Reserved stock may be out of step with orders.",
            abs(b["available"]) or 1, {"product": b["product"], "available": b["available"]},
        ))
    return out


def apply_reviews(flags: list[dict], reviews: dict[str, dict]) -> list[dict]:
    """reviews: subject_key -> {status, note, count}. A dismissed flag stays hidden until it gets worse (its count grows).
    Watching and confirmed flags always stay visible with their status."""
    out = []
    for f in flags:
        r = reviews.get(f["subject_key"])
        if r and r["status"] == "dismissed" and f["count"] <= r["count"]:
            continue
        status = "open"
        if r and not (r["status"] == "dismissed" and f["count"] > r["count"]):
            status = r["status"]
        out.append({**f, "status": status, "note": r["note"] if r and status != "open" else ""})
    order = {"open": 0, "watching": 1, "confirmed": 2}
    out.sort(key=lambda f: (order.get(f["status"], 3), -f["count"], f["title"]))
    return out
