"""Rules for shopper accounts. Pure functions: standard library only."""
import re

MAX_ADDRESSES = 5
MAX_WISHLIST = 200
SESSION_DAYS = 30
RESET_MINUTES = 60
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")
_KE_PHONE = re.compile(r"^(?:\+?254|0)([17]\d{8})$")
_COMMON = frozenset({"password", "1234567890", "qwertyuiop", "iloveyou12", "letmein123", "welcome123", "password123"})


def normalize_email(raw: object) -> str | None:
    e = str(raw or "").strip().lower()
    return e if len(e) <= 320 and _EMAIL.match(e) else None


def normalize_phone(raw: object) -> str | None:
    """0712 345 678, +254712345678 and 254712345678 all become 254712345678; anything else is None."""
    m = _KE_PHONE.match(str(raw or "").replace(" ", "").replace("-", ""))
    return "254" + m.group(1) if m else None


def password_problem(password: object, email: str) -> str | None:
    p = str(password or "")
    if len(p) < 10:
        return "Use at least 10 characters."
    if len(p) > 128:
        return "Use at most 128 characters."
    if p.lower() in _COMMON:
        return "That password is too common."
    local = re.sub(r"[^a-z0-9]", "", email.split("@", 1)[0].lower())
    if len(local) >= 4 and local in re.sub(r"[^a-z0-9]", "", p.lower()):
        return "Do not use your email name in your password."
    return None


def clean(s: object, limit: int) -> str:
    """Single-spaced text with control characters removed, cut to a length."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(s or ""))).strip()[:limit]


def address_problem(a: dict) -> str | None:
    if not clean(a.get("name"), 120):
        return "Enter the name for this address."
    if normalize_phone(a.get("phone")) is None:
        return "Enter a Kenyan mobile number such as 0712345678."
    if not clean(a.get("county"), 60):
        return "Choose a county."
    if not clean(a.get("address_line"), 200):
        return "Enter the street or building."
    return None


def can_add(existing: int, limit: int) -> bool:
    return existing < limit
