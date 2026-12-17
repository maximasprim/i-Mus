"""Pure demand-forecast rules. A deliberately simple statistical method whose limits are always shown: it is an
estimate from the shop's own past sales, never a promise, and it refuses to guess when there is too little history.
No database and no AI here."""

import math
from datetime import date, timedelta

MIN_COVERAGE_DAYS = 14   # days of history (first sale to yesterday) before any forecast
MIN_TOTAL = 10           # units (or sales) in the window before any forecast
RECENT_DAYS = 28         # the level uses the latest 4 weeks so it follows the shop's current pace
WEEKLY_PATTERN_DAYS = 56 # eight weeks are needed before day-of-week patterns are trusted
Z_80 = 1.2816            # 80% interval
HORIZONS = (7, 14, 30)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def dense(by_day: dict[date, float], first: date, last: date) -> list[tuple[date, float]]:
    """Every day first..last, zero where nothing sold."""
    n = (last - first).days + 1
    return [(first + timedelta(days=i), float(by_day.get(first + timedelta(days=i), 0))) for i in range(max(n, 0))]


def _refuse(reason: str, coverage: int, horizon: int) -> dict:
    return {"ok": False, "reason": reason, "coverage_days": coverage, "horizon_days": horizon}


def weekday_factors(series: list[tuple[date, float]]) -> list[float] | None:
    """Relative strength of each weekday (1.0 = average), only when there are enough weeks and sales to mean something."""
    if len(series) < WEEKLY_PATTERN_DAYS:
        return None
    mean = sum(v for _, v in series) / len(series)
    if mean <= 0:
        return None
    sums, counts = [0.0] * 7, [0] * 7
    for d, v in series:
        sums[d.weekday()] += v
        counts[d.weekday()] += 1
    if min(counts) < 6:
        return None
    return [round((sums[i] / counts[i]) / mean, 2) for i in range(7)]


def forecast(series: list[tuple[date, float]], horizon: int, today: date) -> dict:
    """series: dense daily values ending yesterday. Returns expected total over the next `horizon` days with an
    about-80% range, the method used and plain caveats; or {"ok": False, "reason": ...}."""
    if horizon not in HORIZONS:
        return _refuse("Choose 7, 14 or 30 days.", len(series), horizon)
    coverage = len(series)
    total = sum(v for _, v in series)
    if coverage < MIN_COVERAGE_DAYS:
        return _refuse(f"Not enough history yet: {coverage} days of sales, at least {MIN_COVERAGE_DAYS} are needed.", coverage, horizon)
    if total < MIN_TOTAL:
        return _refuse(f"Too few sales to forecast from: {int(total)} in the period, at least {MIN_TOTAL} are needed.", coverage, horizon)
    recent = series[-RECENT_DAYS:]
    level = sum(v for _, v in recent) / len(recent)
    factors = weekday_factors(series)
    future = [today + timedelta(days=i) for i in range(horizon)]
    if factors:
        expected = sum(level * factors[d.weekday()] for d in future)
        method = "average of the last 4 weeks, adjusted for the day of the week"
    else:
        expected = level * horizon
        method = "average of the last 4 weeks"
    mean = level
    var = sum((v - mean) ** 2 for _, v in recent) / max(len(recent) - 1, 1)
    spread = Z_80 * math.sqrt(var * horizon)
    low = max(0, round(expected - spread))
    high = round(expected + spread)
    zero_share = sum(1 for _, v in recent if v == 0) / len(recent)
    confidence = "medium" if coverage >= WEEKLY_PATTERN_DAYS and zero_share < 0.5 else "low"
    caveats = ["Based only on this shop's past sales. Promotions, stock-outs, holidays and price changes are not accounted for."]
    if coverage < WEEKLY_PATTERN_DAYS:
        caveats.append("Under 8 weeks of history, so weekly patterns are not used and the range is wide.")
    if zero_share >= 0.5:
        caveats.append("Sales are sparse (half or more of recent days had none), so the estimate is rough.")
    return {
        "ok": True, "kind": "statistical forecast", "method": method, "horizon_days": horizon, "coverage_days": coverage,
        "history_used_days": len(recent), "expected": round(expected), "low": low, "high": high, "range": "about 80% likely to fall between low and high",
        "confidence": confidence, "weekday_pattern": dict(zip(WEEKDAYS, factors)) if factors else None, "caveats": caveats,
    }
