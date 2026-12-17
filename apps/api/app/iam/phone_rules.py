"""Phone verification rules. Pure functions (standard library only).
A six-digit code is sent by SMS; only a hash is stored, bound to the user and the number, so a code for one number
cannot confirm another."""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

CODE_TTL = timedelta(minutes=10)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5
MAX_PER_DAY = 5
_KE = re.compile(r"^(?:\+?254|0)([71]\d{8})$")


def normalize(raw: object) -> str | None:
    """Kenyan mobile number in the 2547XXXXXXXX form, or None."""
    m = _KE.match(str(raw or "").replace(" ", "").replace("-", ""))
    return "254" + m.group(1) if m else None


def mask(phone: str | None) -> str | None:
    return None if not phone else phone[:5] + "****" + phone[-3:]


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(user_id: object, phone: str, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{phone}:{code}".encode()).hexdigest()


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def can_send(*, now: datetime, last_sent_at: datetime | None) -> int:
    """0 if a new code may be sent now, else the seconds to wait."""
    if last_sent_at is None:
        return 0
    wait = _aware(last_sent_at) + RESEND_AFTER - _aware(now)
    return max(0, int(wait.total_seconds()) + (1 if wait.total_seconds() % 1 else 0))


def check(*, now: datetime, expires_at: datetime | None, attempts: int, stored_hash: str | None, user_id: object, phone: str | None, code: str) -> str:
    """One of: ok, none (nothing pending), expired, locked (too many wrong tries), wrong."""
    if not stored_hash or not phone or expires_at is None:
        return "none"
    if attempts >= MAX_ATTEMPTS:
        return "locked"
    if _aware(now) >= _aware(expires_at):
        return "expired"
    return "ok" if hmac.compare_digest(hash_code(user_id, phone, code.strip()), stored_hash) else "wrong"
