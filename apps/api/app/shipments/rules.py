"""Rules for shipments (parcels sent for an order). Pure functions: standard library only."""
import re
from urllib.parse import urlsplit

STATUSES = ("shipped", "delivered", "returned")
MAX_PER_ORDER = 10
CARRIERS = ("Own delivery", "G4S", "Sendy", "Wells Fargo", "Fargo Courier", "Easy Coach", "Modern Coast", "Bus or matatu parcel", "Posta", "Other")
_NEXT = {"shipped": {"delivered", "returned"}, "delivered": {"returned"}, "returned": set()}
_TRACK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/#-]{1,58}$")


def clean(raw: object, limit: int) -> str | None:
    s = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(raw or ""))).strip()[:limit]
    return s or None


def input_problems(carrier: object, tracking_number: object, tracking_url: object) -> list[str]:
    out: list[str] = []
    if not clean(carrier, 60):
        out.append("carrier: choose or type who is delivering")
    num = clean(tracking_number, 60)
    if num is not None and not _TRACK.match(num):
        out.append("tracking_number: use letters, numbers and simple punctuation (2 to 60 characters)")
    url = clean(tracking_url, 500)
    if url is not None:
        try:
            parts = urlsplit(url)
            ok = parts.scheme == "https" and bool(parts.hostname) and "." in (parts.hostname or "") and not parts.username and not parts.password
        except ValueError:
            ok = False
        if not ok:
            out.append("tracking_url: must be a full https:// address")
    return out


def can_ship(order_status: str) -> str | None:
    """None when a parcel may be added now, else the reason in words for the person at the desk."""
    if order_status in ("ready_for_dispatch", "dispatched", "delivered"):
        return None
    if order_status in ("pending_payment", "payment_processing"):
        return "This order has not been paid yet."
    if order_status in ("cancelled", "refund_pending", "partially_refunded", "refunded", "returned", "return_requested"):
        return "This order is cancelled, returned or refunded, so nothing should be shipped."
    return "Move the order to Ready for dispatch first."


def should_dispatch(order_status: str) -> bool:
    """Adding the first parcel to an order that is ready also marks the order dispatched."""
    return order_status == "ready_for_dispatch"


def next_status_problem(current: str, new: str) -> str | None:
    if new not in STATUSES:
        return "Status must be shipped, delivered or returned."
    if new == current:
        return None
    if new not in _NEXT.get(current, set()):
        return f"A parcel that is {current} cannot become {new}."
    return None


def order_should_be_delivered(order_status: str, parcel_statuses: list[str]) -> bool:
    """True when the order is dispatched and every parcel that is still travelling has arrived (returned parcels do not count)."""
    live = [s for s in parcel_statuses if s != "returned"]
    return order_status == "dispatched" and bool(live) and all(s == "delivered" for s in live)
