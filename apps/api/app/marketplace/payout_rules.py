"""Seller payout records. Pure functions. A payout RECORDS money the shop owes a seller for a closed period and, later, the
M-Pesa (or bank) reference proving the shop paid it. The platform does not move this money."""
import re
from datetime import date

STATUSES = ("pending", "paid", "cancelled")
TRANSITIONS = {"pending": ("paid", "cancelled"), "paid": (), "cancelled": ()}
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{3,39}$")


def can_transition(cur: str, new: str) -> bool:
    return new in TRANSITIONS.get(cur, ())


def period_problem(start: date, end: date, today: date) -> str | None:
    """A payout covers whole days that are finished, so a late sale cannot be missed."""
    if start > end:
        return "The start date must not be after the end date."
    if end >= today:
        return "Choose a period that ends before today."
    return None


def overlaps(start: date, end: date, existing: list[tuple[date, date]]) -> bool:
    return any(start <= e and s <= end for s, e in existing)


def reference_problem(ref: object) -> str | None:
    if not isinstance(ref, str) or not REF_RE.match(ref.strip()):
        return "Enter the payment reference (for example the M-Pesa code), 4 to 40 letters or numbers."
    return None
