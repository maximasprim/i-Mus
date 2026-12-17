"""Order disputes. Pure functions. A dispute records a shopper's complaint, the seller's reply and the shop's decision.
It never moves money: if the shop decides to refund, it does so on the order's refund screen."""
import re

REASONS = {"not_received": "Never arrived", "damaged": "Arrived damaged", "wrong_item": "Wrong item", "not_as_described": "Not as described", "other": "Something else"}
STATUSES = ("open", "seller_replied", "resolved_refund", "resolved_no_action")
OUTCOMES = {"refund": "resolved_refund", "no_action": "resolved_no_action"}
TRANSITIONS = {
    "open": ("seller_replied", "resolved_refund", "resolved_no_action"),
    "seller_replied": ("resolved_refund", "resolved_no_action"),
    "resolved_refund": (),
    "resolved_no_action": (),
}
NOT_DISPUTABLE_ORDER_STATES = ("pending_payment", "payment_processing", "cancelled")
_TAGS = re.compile(r"<[^>]*>")


def _text(v: object, limit: int) -> str:
    return _TAGS.sub("", str(v or "")).replace("\r", "").strip()[:limit]


def can_transition(cur: str, new: str) -> bool:
    return new in TRANSITIONS.get(cur, ())


def is_final(status: str) -> bool:
    return not TRANSITIONS.get(status, ())


def order_problem(order_status: str) -> str | None:
    if order_status in NOT_DISPUTABLE_ORDER_STATES:
        return "A problem can only be reported for an order that has been paid."
    return None


def validate_open(data: dict) -> tuple[dict | None, list[str]]:
    errs: list[str] = []
    reason = str(data.get("reason") or "")
    message = _text(data.get("message"), 1000)
    if reason not in REASONS:
        errs.append("Choose what went wrong.")
    if len(message) < 10:
        errs.append("Tell us what happened (at least 10 characters).")
    if errs:
        return None, errs
    return {"reason": reason, "message": message}, []


def validate_reply(message: object) -> tuple[str | None, str | None]:
    m = _text(message, 1000)
    if len(m) < 5:
        return None, "Write your reply (at least 5 characters)."
    return m, None


def validate_resolution(outcome: object, note: object) -> tuple[dict | None, str | None]:
    if outcome not in OUTCOMES:
        return None, "Choose refund or no action."
    n = _text(note, 500)
    if len(n) < 3:
        return None, "Add a short note explaining the decision."
    return {"status": OUTCOMES[outcome], "note": n}, None
