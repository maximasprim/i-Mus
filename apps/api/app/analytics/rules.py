"""Pure reporting rules: date ranges in Kenya time, daily buckets, growth, CSV safety. No database here."""

from datetime import date, datetime, timedelta, timezone

EAT = timezone(timedelta(hours=3))  # Kenya has no daylight saving, so a fixed offset is exact
MAX_DAYS = 366
DEFAULT_DAYS = 30


def parse_range(start: str | None, end: str | None, today: date) -> tuple[date, date, str | None]:
    """Inclusive [start, end] in Kenya dates. Defaults to the last 30 days ending today. Returns (start, end, problem)."""
    try:
        e = date.fromisoformat(end) if end else today
        s = date.fromisoformat(start) if start else e - timedelta(days=DEFAULT_DAYS - 1)
    except ValueError:
        return today, today, "Dates must look like 2026-10-18."
    if s > e:
        return s, e, "The start date must not be after the end date."
    if e > today:
        e = today
        if s > e:
            return s, e, "The start date must not be in the future."
    if (e - s).days + 1 > MAX_DAYS:
        return s, e, f"Choose a range of at most {MAX_DAYS} days."
    return s, e, None


def utc_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """[from, to) in UTC covering whole Kenya days start..end inclusive."""
    lo = datetime(start.year, start.month, start.day, tzinfo=EAT)
    hi = lo + timedelta(days=(end - start).days + 1)
    return lo.astimezone(timezone.utc), hi.astimezone(timezone.utc)


def previous_range(start: date, end: date) -> tuple[date, date]:
    """The same number of days immediately before start."""
    n = (end - start).days + 1
    return start - timedelta(days=n), start - timedelta(days=1)


def day_of(dt: datetime) -> date:
    """Kenya calendar day of a timestamp (naive timestamps are taken as UTC, which is what SQLite returns)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(EAT).date()


def daily_series(start: date, end: date, entries: list[tuple[datetime, int]]) -> list[dict]:
    """One row per day, including days with nothing: {date, net_minor, sales_minor, refunds_minor, sales}."""
    days: dict[date, dict] = {}
    d = start
    while d <= end:
        days[d] = {"date": d.isoformat(), "sales": 0, "sales_minor": 0, "refunds_minor": 0, "net_minor": 0}
        d += timedelta(days=1)
    for ts, amount in entries:
        row = days.get(day_of(ts))
        if row is None:
            continue
        if amount > 0:
            row["sales"] += 1
            row["sales_minor"] += amount
        else:
            row["refunds_minor"] += -amount
        row["net_minor"] += amount
    return list(days.values())


def totals(series: list[dict]) -> dict:
    sales = sum(r["sales"] for r in series)
    gross = sum(r["sales_minor"] for r in series)
    return {
        "sales": sales, "sales_minor": gross, "refunds_minor": sum(r["refunds_minor"] for r in series),
        "net_minor": sum(r["net_minor"] for r in series), "average_sale_minor": gross // sales if sales else 0,
    }


def growth_pct(current: int, previous: int) -> float | None:
    """Percent change, one decimal; None when there is nothing to compare with (never a made-up 100%)."""
    if previous <= 0:
        return None
    return round((current - previous) * 100 / previous, 1)


def csv_safe(value: object) -> str:
    """Stops spreadsheet formula injection: a text cell starting with = + - @ (or tab/CR) is prefixed with a quote."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)  # real numbers (including negatives) are safe and must stay numbers
    s = str(value)
    if s and s[0] in "=+-@\t\r":
        s = "'" + s
    if any(c in s for c in ',"\n\r'):
        s = '"' + s.replace('"', '""') + '"'
    return s


def csv_rows(header: list[str], rows: list[list[object]]) -> str:
    out = [",".join(csv_safe(h) for h in header)]
    for r in rows:
        out.append(",".join(csv_safe(c) for c in r))
    return "\r\n".join(out) + "\r\n"
