"""The order lifecycle. Only transitions listed here are valid."""

STATES = (
    "pending_payment", "payment_processing", "paid", "confirmed", "processing", "ready_for_dispatch",
    "dispatched", "delivered", "cancelled", "return_requested", "returned", "refund_pending",
    "partially_refunded", "refunded",
)

TRANSITIONS: dict[str, frozenset[str]] = {
    "pending_payment": frozenset({"payment_processing", "paid", "cancelled"}),
    "payment_processing": frozenset({"pending_payment", "paid", "cancelled"}),
    # Once money has been taken an order is never simply "cancelled": it goes through a refund.
    "paid": frozenset({"confirmed", "refund_pending"}),
    "confirmed": frozenset({"processing", "refund_pending"}),
    "processing": frozenset({"ready_for_dispatch", "refund_pending"}),
    "ready_for_dispatch": frozenset({"dispatched", "refund_pending"}),
    "dispatched": frozenset({"delivered", "return_requested"}),
    "delivered": frozenset({"return_requested", "refund_pending"}),
    "return_requested": frozenset({"returned", "delivered"}),
    "returned": frozenset({"refund_pending"}),
    "refund_pending": frozenset({"partially_refunded", "refunded"}),
    "partially_refunded": frozenset({"refund_pending", "refunded"}),
    "cancelled": frozenset(),
    "refunded": frozenset(),
}

# Owned by the payments module (not built yet). Staff cannot set these by hand, because an order must
# never become "paid" because someone said so.
PAYMENT_OWNED = frozenset({"payment_processing", "paid", "refund_pending", "partially_refunded", "refunded"})

assert set(TRANSITIONS) == set(STATES), "every state needs an entry"
