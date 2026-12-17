"""Pure account-safety rules (no database, no framework) so they run under plain `python -m unittest`."""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta

RESET_TTL = timedelta(hours=1)
VERIFY_TTL = timedelta(days=3)

_COMMON = frozenset({"password", "1234567890", "qwertyuiop", "iloveyou12", "letmein123", "welcome123", "password123", "admin12345"})


def new_token() -> tuple[str, str]:
    """(plain, hash). Only the hash is stored; the plain value exists in the email and nowhere else."""
    plain = secrets.token_urlsafe(32)
    return plain, hash_token(plain)


def hash_token(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def hashes_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def is_expired(expires_at: datetime, now: datetime) -> bool:
    if expires_at.tzinfo is None and now.tzinfo is not None:  # SQLite hands back naive datetimes
        now = now.replace(tzinfo=None)
    return now >= expires_at


def session_is_stale(token_version: int | None, user_version: int) -> bool:
    """A session token carries the user's token_version at login. A password reset bumps it, which ends
    every older session. (A counter, not the issue time: `iat` only has whole-second resolution.)"""
    return (token_version or 0) != user_version


def password_problem(password: str, email: str) -> str | None:
    if len(password) < 10:
        return "Use at least 10 characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    low = password.lower()
    if low in _COMMON:
        return "That password is too common."
    local = re.sub(r"[^a-z0-9]", "", email.split("@", 1)[0].lower())
    if len(local) >= 4 and local in re.sub(r"[^a-z0-9]", "", low):
        return "Do not use your email name in your password."
    if len(set(password)) < 4:
        return "Use a more varied password."
    return None
