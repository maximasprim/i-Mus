"""Second factor for sign-in: authenticator-app codes and one-time recovery codes."""
import time

from sqlalchemy.orm import Session

from app.core import qr, secretbox
from app.core.db import utcnow
from app.iam import totp
from app.iam.models import User

ISSUER = "Commerce SaaS"


def now() -> float:
    return time.time()  # a function so tests can move the clock


def _secret(user: User) -> str | None:
    return secretbox.decrypt(user.totp_secret)


def enabled(user: User) -> bool:
    return user.totp_enabled_at is not None and bool(user.totp_secret)


def check(db: Session, user: User, code: str) -> bool:
    """True if `code` is a fresh authenticator code or an unused recovery code (which is then used up)."""
    code = (code or "").strip()
    secret = _secret(user)
    if not code or not secret:
        return False
    step = totp.verify(secret, code, now(), user.totp_last_counter)
    if step is not None:
        user.totp_last_counter = step
        return True
    left = totp.use_recovery(code, list(user.recovery_hashes or []))
    if left is not None:
        user.recovery_hashes = left
        return True
    return False


def begin_setup(user: User) -> dict:
    """Creates a pending secret (not active until a code proves the app works). Replaces any earlier pending secret."""
    secret = totp.new_secret()
    user.totp_secret = secretbox.encrypt(secret)
    user.totp_enabled_at = None
    user.totp_last_counter = None
    user.recovery_hashes = None
    uri = totp.otpauth_uri(secret, user.email, ISSUER)
    try:
        picture = qr.svg(uri)
    except ValueError:  # an unusually long email address: the typed key still works
        picture = None
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": picture}


def finish_setup(user: User, code: str) -> list[str] | None:
    """Activates MFA if the code is right. Returns the recovery codes (shown once), or None."""
    secret = _secret(user)
    if not secret or user.totp_enabled_at is not None:
        return None
    step = totp.verify(secret, code, now(), None)
    if step is None:
        return None
    codes = totp.new_recovery_codes()
    user.totp_enabled_at = utcnow()
    user.totp_last_counter = step
    user.recovery_hashes = [totp.hash_recovery(c) for c in codes]
    return codes


def clear(user: User) -> None:
    user.totp_secret = user.totp_enabled_at = user.totp_last_counter = user.recovery_hashes = None
