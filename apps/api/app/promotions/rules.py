"""Pure discount-code rules. Money is integer minor units (100 = KES 1). Percent values are basis points
(1000 = 10%). Discounts are floored to a whole shilling so an order total stays payable by M-Pesa."""

import re
from datetime import datetime

KINDS = ("percent", "fixed")
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,29}$")
UNIT = 100


def normalize_code(raw: object) -> str | None:
    """Codes are typed by shoppers, so case and spaces are forgiven; anything else invalid is None."""
    if not isinstance(raw, str):
        return None
    code = re.sub(r"\s+", "", raw).upper()
    return code if CODE_RE.match(code) else None


def value_problem(kind: object, value: object) -> str | None:
    if kind not in KINDS:
        return "Choose percent or fixed amount."
    if isinstance(value, bool) or not isinstance(value, int):
        return "Value must be a whole number."
    if kind == "percent" and not 1 <= value <= 10000:
        return "Percent must be between 0.01% and 100%."
    if kind == "fixed" and not UNIT <= value <= 100_000_000:
        return "A fixed discount must be at least KES 1."
    return None


def discount_for(kind: str, value: int, subtotal_minor: int) -> int:
    """Discount in minor units: never more than the subtotal, floored to a whole shilling."""
    raw = subtotal_minor * value // 10000 if kind == "percent" else value
    return max(0, min(raw, subtotal_minor)) // UNIT * UNIT


def refusal(
    promo: dict, *, subtotal_minor: int, now: datetime, times_used: int, used_by_this_phone: int,
) -> str | None:
    """None when the code can be used now; otherwise a message safe to show the shopper.
    promo keys: is_active, starts_at, ends_at, min_subtotal_minor, max_uses, per_customer_limit, kind, value."""
    if not promo["is_active"]:
        return "This code is not valid."
    if promo.get("starts_at") and now < promo["starts_at"]:
        return "This code is not active yet."
    if promo.get("ends_at") and now >= promo["ends_at"]:
        return "This code has expired."
    if promo.get("max_uses") is not None and times_used >= promo["max_uses"]:
        return "This code has been fully used."
    if promo.get("per_customer_limit") is not None and used_by_this_phone >= promo["per_customer_limit"]:
        return "You have already used this code."
    minimum = promo.get("min_subtotal_minor") or 0
    if subtotal_minor < minimum:
        return f"Spend at least KES {minimum // UNIT:,} to use this code."
    if discount_for(promo["kind"], promo["value"], subtotal_minor) <= 0:
        return "This code gives no discount on this order."
    return None


def window_problem(starts_at: datetime | None, ends_at: datetime | None) -> str | None:
    if starts_at and ends_at and ends_at <= starts_at:
        return "The end date must be after the start date."
    return None
