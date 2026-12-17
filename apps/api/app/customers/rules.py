"""Pure customer rules: what counts as spend, segments, and cleaning staff-entered notes and tags."""

import re
from datetime import datetime, timedelta

# Orders whose money the shop has kept. Unpaid, cancelled, returned and refunded orders do not count as spend.
COUNTED_STATUSES = frozenset({"paid", "confirmed", "processing", "ready_for_dispatch", "dispatched", "delivered", "partially_refunded"})
LAPSED_AFTER = timedelta(days=90)
MAX_TAGS = 10
MAX_NOTE = 2000
_WS = re.compile(r"\s+")


def summarize(orders: list[dict]) -> dict:
    """orders: [{status, total_minor, created_at}]. Returns count, spent, first and last counted order dates."""
    counted = [o for o in orders if o["status"] in COUNTED_STATUSES]
    return {
        "orders": len(counted),
        "spent_minor": sum(o["total_minor"] for o in counted),
        "first_order_at": min((o["created_at"] for o in counted), default=None),
        "last_order_at": max((o["created_at"] for o in counted), default=None),
    }


def segment(orders_count: int, last_order_at: datetime | None, now: datetime) -> str:
    """prospect: never paid; new: one order; repeat: two or more; lapsed: has ordered but not within 90 days."""
    if orders_count <= 0 or last_order_at is None:
        return "prospect"
    if now - last_order_at > LAPSED_AFTER:
        return "lapsed"
    return "repeat" if orders_count >= 2 else "new"


def clean_tags(tags: object) -> tuple[list[str] | None, str | None]:
    if not isinstance(tags, list):
        return None, "Tags must be a list."
    out: list[str] = []
    for t in tags:
        if not isinstance(t, str):
            return None, "Each tag must be text."
        c = _WS.sub(" ", t).strip().lower()
        if not c:
            continue
        if len(c) > 30:
            return None, "A tag can be at most 30 characters."
        if c not in out:
            out.append(c)
    if len(out) > MAX_TAGS:
        return None, f"At most {MAX_TAGS} tags."
    return out, None


def clean_note(note: object) -> tuple[str | None, str | None]:
    if note is None:
        return "", None
    if not isinstance(note, str):
        return None, "Notes must be text."
    n = note.strip()
    if len(n) > MAX_NOTE:
        return None, f"Notes are limited to {MAX_NOTE} characters."
    return n, None


def should_fill_name(current: str | None, incoming: str | None) -> bool:
    """A shopper's checkout name fills an empty name but never overwrites one staff may have corrected."""
    return bool(incoming and incoming.strip()) and not (current and current.strip())


def should_fill_email(current: str | None, incoming: str | None) -> bool:
    return bool(incoming) and not current
