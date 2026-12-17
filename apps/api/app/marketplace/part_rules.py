"""Vendor order parts ("child orders"). Pure functions. One customer order (the parent) can hold lines from several sellers;
each seller gets one part with only their own lines. A part tracks the seller's fulfilment and never touches payment."""
import re

STATUSES = ("new", "accepted", "rejected", "packed", "shipped", "delivered")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "new": ("accepted", "rejected"),
    "accepted": ("packed",),
    "packed": ("shipped",),
    "shipped": ("delivered",),
    "rejected": (),
    "delivered": (),
}
ORDER_NOT_READY = ("pending_payment", "payment_processing", "cancelled")
SHARES_CUSTOMER_DETAILS = ("accepted", "packed", "shipped", "delivered")


def can_transition(cur: str, new: str) -> bool:
    return new in TRANSITIONS.get(cur, ())


def order_ready(order_status: str) -> bool:
    """A seller may act only on an order the customer has paid for."""
    return order_status not in ORDER_NOT_READY


def group_lines(lines: list[dict]) -> dict[str, dict]:
    """lines: [{vendor_id|None, name, quantity, unit_price_minor, variant_label?}]. Returns {vendor_id: {lines, gross_minor, units}}
    for seller lines only (the shop's own lines need no part)."""
    out: dict[str, dict] = {}
    for ln in lines:
        vid = ln.get("vendor_id")
        if vid is None:
            continue
        g = out.setdefault(vid, {"lines": [], "gross_minor": 0, "units": 0})
        qty, price = int(ln["quantity"]), int(ln["unit_price_minor"])
        g["lines"].append({"name": ln["name"], "variant_label": ln.get("variant_label"), "quantity": qty, "unit_price_minor": price, "line_total_minor": qty * price})
        g["gross_minor"] += qty * price
        g["units"] += qty
    return out


def clean_note(note: object) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", str(note or "")).split())[:300]


def transition_problem(cur: str, new: str, order_status: str, note: str) -> str | None:
    if new not in STATUSES:
        return "Unknown status."
    if not order_ready(order_status):
        return "The customer has not paid for this order yet."
    if not can_transition(cur, new):
        return f"A part that is {cur} cannot move to {new}."
    if new == "rejected" and len(note) < 3:
        return "Say why you are rejecting it."
    return None
