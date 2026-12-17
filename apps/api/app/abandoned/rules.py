"""Pure rules for reminding shoppers about orders they started but did not pay for. No database here."""
from datetime import datetime, timedelta, timezone

MIN_DELAY = 10          # minutes: never nag someone who is still in the middle of paying
DEFAULT_DELAY = 30
MIN_LEFT = 15           # minutes of the stock hold that must remain, or the reminder would arrive after the order is cancelled
BATCH = 200


def parse_settings(settings: dict | None, hold_minutes: int) -> dict:
    """Reads the shop's settings. Off unless the shop turned it on. The delay is kept inside the stock-hold window."""
    s = settings or {}
    top = max(MIN_DELAY, hold_minutes - MIN_LEFT)
    raw = s.get("abandoned_delay_minutes", DEFAULT_DELAY)
    delay = raw if isinstance(raw, int) and not isinstance(raw, bool) else DEFAULT_DELAY
    return {"enabled": s.get("abandoned_reminders") is True, "delay_minutes": min(max(delay, MIN_DELAY), top), "max_delay_minutes": top}


def settings_problem(enabled: object, delay: object, hold_minutes: int) -> str | None:
    if not isinstance(enabled, bool):
        return "enabled must be true or false."
    top = max(MIN_DELAY, hold_minutes - MIN_LEFT)
    if isinstance(delay, bool) or not isinstance(delay, int) or not MIN_DELAY <= delay <= top:
        return f"The wait must be a whole number of minutes from {MIN_DELAY} to {top}."
    return None


def window(now: datetime, delay_minutes: int, hold_minutes: int) -> tuple[datetime, datetime]:
    """Orders created in [earliest, latest] are due: old enough to be abandoned, young enough to still be held."""
    return now - timedelta(minutes=hold_minutes), now - timedelta(minutes=delay_minutes)


def _utc(d: datetime) -> datetime:
    """SQLite hands back naive datetimes and Postgres aware ones; treat naive as UTC so both compare."""
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def due(status: str, email: str | None, already_reminded: bool, created_at: datetime, now: datetime, delay_minutes: int, hold_minutes: int) -> bool:
    if status != "pending_payment" or not email or already_reminded:
        return False
    earliest, latest = window(now, delay_minutes, hold_minutes)
    return _utc(earliest) < _utc(created_at) <= _utc(latest)


def hold_left_minutes(created_at: datetime, now: datetime, hold_minutes: int) -> int:
    return max(0, int(hold_minutes - (_utc(now) - _utc(created_at)).total_seconds() // 60))


def human_wait(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} minutes"
    h, m = divmod(minutes, 60)
    return f"{h} hour{'s' if h != 1 else ''}" + (f" {m} minutes" if m else "")
