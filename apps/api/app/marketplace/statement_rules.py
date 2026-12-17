"""Seller statements and payouts maths. Pure functions. Nothing here moves money."""
from app.marketplace.rules import commission_minor


def allocate(total: int, weights: dict[str | None, int]) -> dict[str | None, int]:
    """Splits `total` (whole minor units) across keys in proportion to `weights`, with the exact sum preserved
    (largest remainder; ties broken by key order so the answer never varies)."""
    wsum = sum(weights.values())
    if total <= 0 or wsum <= 0:
        return {k: 0 for k in weights}
    base = {k: total * w // wsum for k, w in weights.items()}
    left = total - sum(base.values())
    order = sorted(weights, key=lambda k: (-(total * weights[k] % wsum), "" if k is None else str(k)))
    for k in order[:left]:
        base[k] += 1
    return base


def refund_shares(order_lines: list[dict], refund_minor: int) -> dict[str, int]:
    """A refund on one order, shared across the order's lines by line value. order_lines: [{vendor_id|None, line_minor}].
    Returns the part that belongs to each seller (the shop's own lines are left out: that part is the shop's)."""
    weights: dict[str | None, int] = {}
    for ln in order_lines:
        weights[ln.get("vendor_id")] = weights.get(ln.get("vendor_id"), 0) + int(ln["line_minor"])
    shares = allocate(refund_minor, weights)
    return {k: v for k, v in shares.items() if k is not None and v}


def build_statements(lines: list[dict], vendors: dict[str, dict]) -> list[dict]:
    """lines: [{vendor_id|None, units, gross_minor, refund_minor?}] limited to the period. vendors: {id: {name, commission_bps}}.
    Commission is charged on sales less refunds (never below zero). Own-shop lines are left out.
    net_to_seller = sales - refunds - commission, and may be negative when refunds exceed the period's sales."""
    acc: dict[str, dict] = {}
    for ln in lines:
        vid = ln.get("vendor_id")
        if vid is None or vid not in vendors:
            continue
        a = acc.setdefault(vid, {"units": 0, "gross_minor": 0, "refund_minor": 0})
        a["units"] += int(ln.get("units", 0))
        a["gross_minor"] += int(ln.get("gross_minor", 0))
        a["refund_minor"] += int(ln.get("refund_minor", 0))
    out = []
    for vid, a in acc.items():
        bps = int(vendors[vid]["commission_bps"])
        c = commission_minor(max(a["gross_minor"] - a["refund_minor"], 0), bps)
        out.append({"vendor_id": vid, "name": vendors[vid]["name"], "commission_bps": bps, "units": a["units"], "gross_minor": a["gross_minor"],
                    "refund_minor": a["refund_minor"], "commission_minor": c, "net_to_seller_minor": a["gross_minor"] - a["refund_minor"] - c})
    out.sort(key=lambda s: (-s["gross_minor"], s["name"]))
    return out


def totals(statements: list[dict]) -> dict:
    return {k: sum(s[k] for s in statements) for k in ("units", "gross_minor", "refund_minor", "commission_minor", "net_to_seller_minor")}


def pct(part: int, whole: int) -> float | None:
    """A percentage to one decimal place, or None when there is nothing to divide by (never a made-up 0 or 100)."""
    return None if whole <= 0 else round(part * 1000 / whole) / 10


def performance_row(name: str, parts: dict[str, int], disputes: int, gross_minor: int, refund_minor: int) -> dict:
    """parts: counts by part status in the period. Rates are None when there is no data behind them."""
    total = sum(parts.values())
    decided = total - parts.get("new", 0)
    accepted = decided - parts.get("rejected", 0)
    return {
        "name": name, "orders": total, "delivered": parts.get("delivered", 0), "rejected": parts.get("rejected", 0), "still_new": parts.get("new", 0),
        "acceptance_rate_pct": pct(accepted, decided), "delivered_rate_pct": pct(parts.get("delivered", 0), accepted),
        "disputes": disputes, "dispute_rate_pct": pct(disputes, total), "gross_minor": gross_minor, "refund_minor": refund_minor,
        "refund_rate_pct": pct(refund_minor, gross_minor),
    }
