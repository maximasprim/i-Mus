"""Pure money rules for refunds and the ledger. No database, no framework: these run under plain
`python -m unittest`, so they can be checked even where nothing is installed."""
import re

RECEIPT_RE = re.compile(r"^[A-Z0-9]{10}$")  # M-Pesa transaction codes, e.g. QGR7ABC123

# Order states from which money can go back. A cancelled order qualifies only because a payment can land
# after staff cancelled it (the money was taken and must be returned).
REFUNDABLE_STATES = frozenset({
    "paid", "confirmed", "processing", "ready_for_dispatch", "delivered", "returned",
    "refund_pending", "partially_refunded", "cancelled",
})


def refundable_minor(paid_minor: int, refunded_minor: int) -> int:
    return max(0, paid_minor - refunded_minor)


def refund_block_reason(order_status: str, paid_minor: int, refunded_minor: int, amount_minor: int) -> str | None:
    """None when the refund may be recorded, otherwise a message for the person recording it."""
    if amount_minor <= 0:
        return "The refund amount must be more than zero."
    if paid_minor <= 0:
        return "No payment has been received for this order."
    if order_status not in REFUNDABLE_STATES:
        return f"An order that is {order_status.replace('_', ' ')} cannot be refunded."
    left = refundable_minor(paid_minor, refunded_minor)
    if amount_minor > left:
        return f"Only {left} (minor units) can still be refunded on this order."
    return None


def refund_final_status(paid_minor: int, refunded_total_minor: int) -> str:
    return "refunded" if refunded_total_minor >= paid_minor else "partially_refunded"


def sale_entry_valid(amount_minor: int, receipt: str | None) -> bool:
    return amount_minor > 0 and bool(receipt) and RECEIPT_RE.match(receipt or "") is not None


def restock_block_reason(final_status: str, units_sold: int, units_returned: int) -> str | None:
    """Putting refunded goods back on the shelf is only offered when the whole order is refunded and the goods
    actually left the shelf (dispatch consumed them), and never twice."""
    if final_status != "refunded":
        return "Goods can be put back on the shelf only when the whole order is refunded."
    if units_sold <= 0:
        return "No stock was taken for this order (it was not dispatched), so there is nothing to put back."
    if units_returned >= units_sold:
        return "The goods from this order were already put back on the shelf."
    return None
