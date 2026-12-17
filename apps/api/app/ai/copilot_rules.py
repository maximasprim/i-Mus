"""Pure rules for the Commerce Copilot: the fixed tool catalogue, period resolution, plan validation, listing-quality
and reorder maths, and a check that an AI-written answer only uses numbers that came from the data."""

import re
from datetime import date, timedelta

PERIODS = ("today", "yesterday", "last_7_days", "last_week", "last_30_days", "this_month", "last_month")


def resolve_period(period: str, today: date) -> tuple[date, date] | None:
    """Kenya-date range [start, end] for a named period; the model never does date arithmetic."""
    if period == "today":
        return today, today
    if period == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if period == "last_7_days":
        return today - timedelta(days=6), today
    if period == "last_30_days":
        return today - timedelta(days=29), today
    if period == "last_week":  # the previous Monday to Sunday
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if period == "this_month":
        return today.replace(day=1), today
    if period == "last_month":
        first = today.replace(day=1)
        last = first - timedelta(days=1)
        return last.replace(day=1), last
    return None


# name -> (description for the planner, {arg: validator-kind})
TOOLS: dict[str, dict] = {
    "sales_summary": {"about": "Sales totals, refunds, average sale and growth for a period.", "args": {"period": "period"}},
    "top_products": {"about": "Best-selling products for a period.", "args": {"period": "period", "limit": "limit"}},
    "low_stock": {"about": "Products or sizes/colours running low on stock.", "args": {"threshold": "threshold"}},
    "reorder_suggestions": {"about": "What to reorder, from recent sales speed and current stock.", "args": {"days": "days"}},
    "demand_forecast": {"about": "Expected sales and units for the next 7, 14 or 30 days, with a range, from past sales. Refuses when history is short.", "args": {"horizon": "horizon"}},
    "weak_listings": {"about": "Published products whose listing needs work (short description, no photo).", "args": {"limit": "limit"}},
}
DEFAULTS = {"period": "last_30_days", "limit": 10, "threshold": 5, "days": 30, "horizon": 14}


def _clean_arg(kind: str, value: object) -> object | None:
    if kind == "period":
        return value if value in PERIODS else None
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if kind == "horizon":
        return value if value in (7, 14, 30) else None
    ranges = {"limit": (1, 20), "threshold": (0, 1000), "days": (7, 90)}
    lo, hi = ranges[kind]
    return value if lo <= value <= hi else None


def validate_plan(obj: object) -> tuple[dict | None, str | None]:
    """The planner's JSON -> {"tool", "args"} with every arg checked and defaulted; or (None, reason).
    {"tool": "none"} is a valid answer meaning the question is outside what the copilot can look up."""
    if not isinstance(obj, dict):
        return None, "The plan was not an object."
    tool = obj.get("tool")
    if tool == "none":
        return {"tool": "none", "args": {}}, None
    if tool not in TOOLS:
        return None, "Unknown tool."
    given = obj.get("args") if isinstance(obj.get("args"), dict) else {}
    args: dict = {}
    for name, kind in TOOLS[tool]["args"].items():
        if name in given:
            v = _clean_arg(kind, given[name])
            if v is None:
                return None, f"Bad value for {name}."
            args[name] = v
        else:
            args[name] = DEFAULTS[name]
    return {"tool": tool, "args": args}, None


def tool_catalogue_text() -> str:
    lines = []
    for name, spec in TOOLS.items():
        a = ", ".join(f"{k} ({'one of ' + '/'.join(PERIODS) if v == 'period' else 'whole number'})" for k, v in spec["args"].items())
        lines.append(f"- {name}: {spec['about']} Arguments: {a}.")
    return "\n".join(lines)


# ---------- listing quality ----------

MIN_DESCRIPTION = 40


def listing_issues(description: str, image_count: int) -> list[str]:
    issues = []
    d = (description or "").strip()
    if not d:
        issues.append("no description")
    elif len(d) < MIN_DESCRIPTION:
        issues.append("description is very short")
    if image_count == 0:
        issues.append("no photo")
    return issues


# ---------- reorder suggestions (a statistical estimate, not a forecast of demand shocks) ----------

MIN_HISTORY_DAYS = 14   # the shop must have been selling at least this long
MIN_UNITS = 3           # and sold at least this many units of the product in the window
LEAD_DAYS = 14          # assumed time for a delivery to arrive
COVER_DAYS = 30         # how many days of sales a reorder should cover


def reorder_advice(units_sold: int, window_days: int, available: int) -> dict | None:
    """None when there is too little data to say anything. Otherwise speed, days of stock left and a suggested quantity."""
    if window_days <= 0 or units_sold < MIN_UNITS:
        return None
    per_day = units_sold / window_days
    cover = available / per_day if per_day > 0 else None
    target = int(-(-per_day * (LEAD_DAYS + COVER_DAYS) // 1))  # ceil
    need = max(0, target - available)
    return {
        "units_per_day": round(per_day, 2), "days_of_stock_left": None if cover is None else round(cover, 1),
        "reorder_now": cover is not None and cover < LEAD_DAYS, "suggested_quantity": need,
    }


def history_is_enough(first_sale_age_days: int | None) -> bool:
    return first_sale_age_days is not None and first_sale_age_days >= MIN_HISTORY_DAYS


# ---------- grounding check ----------

_NUM = re.compile(r"\d[\d,]*\.?\d*")


def _numbers(text: str) -> set[str]:
    out = set()
    for m in _NUM.findall(text):
        n = m.replace(",", "").rstrip(".")
        if n:
            out.add(n)
            if "." in n:
                out.add(n.rstrip("0").rstrip("."))
    return out


def ungrounded_numbers(answer: str, facts_text: str) -> list[str]:
    """Numbers with three or more digits in the answer that do not appear in the data it was given. Small numbers
    (counts like 3 or 12) are allowed because answers naturally count things; big or precise figures must be sourced."""
    known = _numbers(facts_text)
    bad = []
    for n in sorted(_numbers(answer)):
        if len(n.replace(".", "")) >= 3 and n not in known:
            bad.append(n)
    return bad


def validate_answer(obj: object) -> tuple[dict | None, str | None]:
    from app.ai.rules import clean_generated

    if not isinstance(obj, dict):
        return None, "Not an object."
    text = clean_generated(obj.get("answer"), 1500, multiline=True)
    return ({"answer": text}, None) if text else (None, "Empty answer.")
