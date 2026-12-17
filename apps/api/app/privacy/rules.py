"""Pure rules for data export, erasure and retention. No database here.
Erasing removes who someone is, not what the shop did: order numbers, items, totals and the money record stay, because the shop
needs them for its books and tax records. The legal retention period for those records is for a professional to confirm."""
from datetime import datetime, timedelta

FINAL_STATES = frozenset({"delivered", "cancelled", "refunded"})
ERASED_NAME = "Erased customer"
ERASED_PREFIX = "erased-"
MIN_RETENTION_MONTHS = 12
MAX_RETENTION_MONTHS = 120
BATCH = 500
DELIVERY_KEEP = ("method",)  # the delivery method is not personal; the address, town and instructions are


def erased_phone(record_id: object) -> str:
    """A unique stand-in that fits the phone column. Unique because customers are unique per phone number."""
    return f"{ERASED_PREFIX}{str(record_id).replace('-', '')[:12]}"


def is_erased(phone: str | None) -> bool:
    return bool(phone) and str(phone).startswith(ERASED_PREFIX)


def erase_problem(order_statuses: list[str]) -> str | None:
    """Erasing a customer who still has an order in progress would leave the shop unable to deliver it or reach the buyer."""
    open_ = sorted({s for s in order_statuses if s not in FINAL_STATES})
    if open_:
        return f"This customer has orders still in progress ({', '.join(x.replace('_', ' ') for x in open_)}). Finish or cancel them first."
    return None


def scrub_delivery(delivery: dict | None) -> dict:
    d = delivery if isinstance(delivery, dict) else {}
    return {**{k: d[k] for k in DELIVERY_KEEP if k in d}, "erased": True}


def retention_problem(months: object) -> str | None:
    if isinstance(months, bool) or not isinstance(months, int):
        return "Enter a whole number of months, or 0 to keep customer details until a person erases them."
    if months != 0 and not MIN_RETENTION_MONTHS <= months <= MAX_RETENTION_MONTHS:
        return f"Choose 0 (off) or between {MIN_RETENTION_MONTHS} and {MAX_RETENTION_MONTHS} months."
    return None


def parse_retention(settings: dict | None) -> int:
    v = (settings or {}).get("pii_retention_months", 0)
    return v if isinstance(v, int) and not isinstance(v, bool) and retention_problem(v) is None else 0


def cutoff(now: datetime, months: int) -> datetime | None:
    """Orders and customers last active before this moment are due. None when retention is off."""
    return now - timedelta(days=round(months * 30.44)) if months else None


def export_filename(kind: str, stamp: datetime) -> str:
    return f"{kind}-{stamp:%Y%m%d}"


def deletion_blocked_reasons(owned_shops: list[str], platform_role: str | None) -> list[str]:
    """Why a staff account cannot be deleted yet. Someone who owns a shop must hand it over (or close it) first."""
    out = []
    if platform_role:
        out.append("This account has platform staff access. Ask a platform owner to remove it first.")
    for name in owned_shops:
        out.append(f"You are the owner of {name}. Hand it to another owner or close it first.")
    return out


def deleted_email(user_id: object) -> str:
    return f"deleted-{str(user_id).replace('-', '')[:16]}@deleted.invalid"
