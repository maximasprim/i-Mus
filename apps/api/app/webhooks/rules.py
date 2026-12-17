"""Rules for outgoing webhooks. Pure functions: standard library only."""
import hashlib
import hmac
import ipaddress
import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

EVENTS = ("order.created", "order.paid", "order.status_changed", "refund.recorded", "review.submitted", "shipment.shipped", "shipment.delivered")
MAX_ENDPOINTS = 5
MAX_ATTEMPTS = 8
DISABLE_AFTER_FAILED = 20  # in a row, then the endpoint is switched off
MAX_BODY_BYTES = 64_000
_HOST = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")


def ip_is_public(ip: str) -> bool:
    """False for loopback, private, link-local (cloud metadata), multicast, reserved and unspecified addresses."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped is not None:
        a = a.ipv4_mapped
    return a.is_global and not a.is_multicast


def url_problem(url: object, *, allow_http: bool = False) -> str | None:
    """None when the address is acceptable. Names are looked up again at send time, so this only checks the shape."""
    text = str(url or "").strip()
    if not text or len(text) > 500:
        return "Enter the full address your system listens on (up to 500 characters)."
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return "That address is not valid."
    allowed = ("https", "http") if allow_http else ("https",)
    if parts.scheme not in allowed:
        return "The address must start with https://."
    if parts.username or parts.password:
        return "Leave the username and password out of the address."
    if parts.fragment:
        return "Leave the # part out of the address."
    host = (parts.hostname or "").lower()
    if not host:
        return "That address has no host name."
    try:
        ipaddress.ip_address(host)
        if not ip_is_public(host):
            return "That address points inside a private network, which webhooks cannot reach."
    except ValueError:
        if host == "localhost" or host.endswith((".local", ".internal", ".localhost")) or "." not in host or not _HOST.match(host):
            return "Use a public host name such as hooks.example.com."
    if port is not None and port in (22, 25, 3306, 5432, 6379, 27017):
        return "That port is not allowed."
    return None


def events_problem(events: object) -> str | None:
    if not isinstance(events, list) or not events:
        return "Choose at least one event."
    bad = [e for e in events if e not in EVENTS]
    if bad:
        return "Unknown event: " + ", ".join(str(b) for b in bad[:3])
    return None


def normalize_events(events: list[str]) -> list[str]:
    return [e for e in EVENTS if e in set(events)]  # fixed order, no duplicates


def serialize(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")


def signature(secret: str, timestamp: int, body: bytes) -> str:
    """HMAC-SHA256 over '<timestamp>.<body>', hex. The receiver recomputes it and compares."""
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def signature_header(secret: str, timestamp: int, body: bytes) -> str:
    return f"t={timestamp},v1={signature(secret, timestamp, body)}"


def verify_header(secret: str, header: str, body: bytes, now_ts: int, tolerance_s: int = 300) -> bool:
    """What a receiver does. Included so shops can copy it and so the format stays tested."""
    try:
        fields = dict(p.split("=", 1) for p in header.split(","))
        ts = int(fields["t"])
    except (ValueError, KeyError):
        return False
    if abs(now_ts - ts) > tolerance_s:
        return False
    return hmac.compare_digest(fields.get("v1", ""), signature(secret, ts, body))


def backoff(attempts: int) -> timedelta:
    """1, 2, 4 ... minutes after each failure, capped at 6 hours."""
    return timedelta(minutes=min(2 ** max(attempts - 1, 0), 360))


def is_success(status_code: int | None) -> bool:
    return status_code is not None and 200 <= status_code < 300


def should_retry(status_code: int | None) -> bool:
    """Network trouble, timeouts, 408, 429 and server errors are retried; other 4xx mean the receiver refused and retrying will not help."""
    if status_code is None:
        return True
    return status_code in (408, 425, 429) or status_code >= 500


def new_secret(token_hex: str) -> str:
    return "whsec_" + token_hex
