"""Time-based one-time passwords (RFC 6238) and recovery codes for multi-factor sign-in. Standard library only.

The secret is a random 160-bit key shown once as base32 for an authenticator app. A code is accepted for the current
30-second step and one step either side (clock drift), and a step can be used only once (a replayed code is refused)."""
import base64
import hashlib
import hmac
import secrets
import struct
import urllib.parse

STEP = 30
DIGITS = 6
WINDOW = 1
RECOVERY_COUNT = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def hotp(secret: str, counter: int, digits: int = DIGITS) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def counter_at(now: float, step: int = STEP) -> int:
    return int(now // step)


def totp(secret: str, now: float, step: int = STEP, digits: int = DIGITS) -> str:
    return hotp(secret, counter_at(now, step), digits)


def verify(secret: str, code: str, now: float, last_counter: int | None = None) -> int | None:
    """The matching time step (to store as last_counter), or None. A step at or before last_counter is refused."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    base = counter_at(now)
    for c in range(base - WINDOW, base + WINDOW + 1):
        if last_counter is not None and c <= last_counter:
            continue
        if hmac.compare_digest(hotp(secret, c), code):
            return c
    return None


def otpauth_uri(secret: str, account: str, issuer: str) -> str:
    label = urllib.parse.quote(f"{issuer}:{account}")
    q = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": STEP})
    return f"otpauth://totp/{label}?{q}"


def new_recovery_codes() -> list[str]:
    """Eight single-use codes like ABCD2-EFGH3. Shown once; only hashes are stored."""
    return ["".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(5)) + "-" + "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(5)) for _ in range(RECOVERY_COUNT)]


def normalise_recovery(code: str) -> str:
    c = "".join(ch for ch in str(code).upper() if ch.isalnum())
    return f"{c[:5]}-{c[5:]}" if len(c) == 10 else ""


def hash_recovery(code: str) -> str:
    return hashlib.sha256(normalise_recovery(code).encode()).hexdigest()


def use_recovery(code: str, stored_hashes: list[str]) -> list[str] | None:
    """The remaining hashes after consuming this code, or None if it is not one of them."""
    if not normalise_recovery(code):
        return None
    h = hash_recovery(code)
    for s in stored_hashes:
        if hmac.compare_digest(s, h):
            return [x for x in stored_hashes if x != s]
    return None
