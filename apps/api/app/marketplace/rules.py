"""Marketplace vendor rules. Pure functions: nothing here touches a database or moves money.

Slice 1 covers vendor applications, approval, commission rates and vendor-listed products. Splitting orders per vendor,
statements and settlements are NOT built: they need a regulated payment arrangement (see docs/marketplace.md)."""
import re

STATUSES = ("applied", "approved", "rejected", "suspended")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "applied": ("approved", "rejected"),
    "approved": ("suspended",),
    "suspended": ("approved",),
    "rejected": (),
}
DEFAULT_COMMISSION_BPS = 1000  # 10.00%
MAX_COMMISSION_BPS = 5000  # a 50% ceiling stops a typo (e.g. 100000) from silently taking a seller's whole sale
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
PHONE_RE = re.compile(r"^(?:\+?254|0)(?:7|1)\d{8}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TAGS = re.compile(r"<[^>]*>")


def can_transition(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, ())


def commission_problem(bps: object) -> str | None:
    if isinstance(bps, bool) or not isinstance(bps, int):
        return "Enter the commission as a whole number of basis points (100 = 1%)."
    if bps < 0 or bps > MAX_COMMISSION_BPS:
        return f"Commission must be between 0 and {MAX_COMMISSION_BPS} basis points ({MAX_COMMISSION_BPS // 100}%)."
    return None


def commission_minor(amount_minor: int, bps: int) -> int:
    """Commission on an amount, rounded half up to a whole minor unit. Informational in slice 1: nothing is charged."""
    return (amount_minor * bps + 5000) // 10000


def _text(v: object, limit: int) -> str:
    return _TAGS.sub("", str(v or "")).strip()[:limit]


def validate_application(data: dict) -> tuple[dict | None, list[str]]:
    errs: list[str] = []
    name = _text(data.get("name"), 120)
    slug = str(data.get("slug") or "").strip().lower()
    email = str(data.get("contact_email") or "").strip().lower()
    phone = re.sub(r"[\s-]", "", str(data.get("contact_phone") or ""))
    if len(name) < 2:
        errs.append("Enter the business name.")
    if not SLUG_RE.match(slug):
        errs.append("The shop address must be 3 to 40 letters, numbers or hyphens.")
    if not EMAIL_RE.match(email):
        errs.append("Enter a valid email address.")
    if phone and not PHONE_RE.match(phone):
        errs.append("Enter a Kenyan phone number such as 0712345678.")
    if errs:
        return None, errs
    return {
        "name": name, "slug": slug, "contact_email": email[:254], "contact_phone": phone or None,
        "description": _text(data.get("description"), 1000),
    }, []
