"""Encrypts small secrets stored in the database (authenticator keys).

With SECRETS_KEY set, values are stored as "enc1:<Fernet token>" (AES-128-CBC + HMAC). The key can be any long random string:
it is hashed into a Fernet key. Without a key (development only) values are stored as they are. Reading handles both forms, so
turning the key on later does not break existing values; they are encrypted the next time they are written.
Losing or changing the key makes encrypted values unreadable: affected users must set up multi-factor sign-in again."""
import base64
import hashlib

from app.core.config import get_settings

PREFIX = "enc1:"


def _fernet():
    key = get_settings().secrets_key
    if not key:
        return None
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def encrypt(value: str) -> str:
    f = _fernet()
    return value if f is None else PREFIX + f.encrypt(value.encode()).decode()


def decrypt(stored: str | None) -> str | None:
    """Returns the plain value, or None if it cannot be read (wrong key, damaged, or encrypted but no key is set)."""
    if stored is None or not stored.startswith(PREFIX):
        return stored
    f = _fernet()
    if f is None:
        return None
    from cryptography.fernet import InvalidToken

    try:
        return f.decrypt(stored[len(PREFIX):].encode()).decode()
    except InvalidToken:
        return None
