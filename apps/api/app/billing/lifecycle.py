"""Pure subscription rules (no database, no framework): when a subscription changes state, how a payment
extends it, and which reminders are due. Runs under plain `python -m unittest`."""
from datetime import datetime, timedelta

GRACE_DAYS = 7  # a lapsed paid subscription keeps working this long before it is cancelled
REMINDER_OFFSETS = (7, 3, 1, 0)  # days before the due date, and the day it falls due
PERIOD_DAYS = {"monthly": 30, "annual": 365}


def _aware(d: datetime, like: datetime) -> datetime:
    """SQLite hands back naive datetimes; compare like with like."""
    if d.tzinfo is None and like.tzinfo is not None:
        return d.replace(tzinfo=like.tzinfo)
    return d


def due_date(status: str, trial_ends_at: datetime | None, current_period_end: datetime | None) -> datetime | None:
    """The moment the subscription needs paying, or None if nothing is owed (free plan, cancelled)."""
    if status == "trialing":
        return trial_ends_at
    if status == "active":
        return current_period_end
    if status == "past_due":  # a lapsed trial has no paid period yet, so its trial end is the date that counts
        return current_period_end or trial_ends_at
    return None


def evaluate(
    status: str, price_monthly_minor: int, trial_ends_at: datetime | None, current_period_end: datetime | None,
    now: datetime, grace_days: int = GRACE_DAYS,
) -> str:
    """The status a subscription should have right now."""
    if status == "cancelled":
        return "cancelled"
    if price_monthly_minor <= 0 and status != "trialing":
        return status  # free plans never lapse
    due = due_date(status, trial_ends_at, current_period_end)
    if due is None:
        return status  # no date on record (set by hand): leave it to a person
    due = _aware(due, now)
    if now < due:
        return status
    if now >= due + timedelta(days=grace_days):
        return "cancelled"
    return "past_due"


def extend_period(current_period_end: datetime | None, now: datetime, cycle: str) -> datetime:
    """New paid-through date. Paying early adds to the time left; paying late starts from today."""
    if cycle not in PERIOD_DAYS:
        raise ValueError("cycle must be monthly or annual")
    start = now
    if current_period_end is not None:
        current_period_end = _aware(current_period_end, now)
        if current_period_end > now:
            start = current_period_end
    return start + timedelta(days=PERIOD_DAYS[cycle])


def invoice_amount(price_monthly_minor: int, price_annual_minor: int, cycle: str) -> int:
    if cycle == "monthly":
        return price_monthly_minor
    if cycle == "annual":
        return price_annual_minor
    raise ValueError("cycle must be monthly or annual")


def reminders_due(due: datetime | None, now: datetime, already_sent: set[int]) -> list[int]:
    """Reminder offsets (days before the due date; 0 = due today or overdue) not yet sent.

    Only the most urgent unsent offset that has been reached is returned, so a long outage does not
    produce a burst of old reminders."""
    if due is None:
        return []
    due = _aware(due, now)
    reached = [o for o in REMINDER_OFFSETS if now >= due - timedelta(days=o) and o not in already_sent]
    return [min(reached)] if reached else []
