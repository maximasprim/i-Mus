"""Pure rules for platform settings and feature flags. No database here."""
import hashlib
import re
from datetime import date

LEVELS = ("info", "warning", "critical")
MAX_CURRENCIES = 20
MAX_LISTED = 200
FLAG_KEY = re.compile(r"^[a-z][a-z0-9_]{2,39}$")
CURRENCY = re.compile(r"^[A-Z]{3}$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

DEFAULTS: dict[str, dict] = {
    "maintenance": {"enabled": False, "message": ""},
    "announcement": {"active": False, "level": "info", "text": "", "until": None},
    "signups_open": {"open": True},
    "currencies": {"supported": ["KES"], "default": "KES"},
}
KEYS = tuple(DEFAULTS)


def _only(value: object, allowed: set[str]) -> str | None:
    if not isinstance(value, dict):
        return "Send an object."
    extra = set(value) - allowed
    return f"Unknown field: {sorted(extra)[0]}." if extra else None


def _text(value: object, name: str, limit: int) -> tuple[str, str | None]:
    if not isinstance(value, str):
        return "", f"{name} must be text."
    v = value.strip()
    if len(v) > limit:
        return "", f"{name} must be at most {limit} characters."
    return v, None


def validate(key: str, value: object) -> tuple[dict | None, str | None]:
    """Returns (clean value, problem). A setting is replaced as a whole; missing fields take their default."""
    if key not in DEFAULTS:
        return None, "Unknown setting."
    d = DEFAULTS[key]
    p = _only(value, set(d))
    if p:
        return None, p
    v = {**d, **value}  # type: ignore[dict-item]
    if key == "maintenance":
        if not isinstance(v["enabled"], bool):
            return None, "enabled must be true or false."
        msg, p = _text(v["message"], "message", 300)
        if p:
            return None, p
        return {"enabled": v["enabled"], "message": msg}, None
    if key == "signups_open":
        if not isinstance(v["open"], bool):
            return None, "open must be true or false."
        return {"open": v["open"]}, None
    if key == "announcement":
        if not isinstance(v["active"], bool):
            return None, "active must be true or false."
        if v["level"] not in LEVELS:
            return None, f"level must be one of {', '.join(LEVELS)}."
        text, p = _text(v["text"], "text", 300)
        if p:
            return None, p
        until = v["until"]
        if until is not None:
            try:
                until = date.fromisoformat(str(until)).isoformat()
            except ValueError:
                return None, "until must look like 2026-12-31."
        if v["active"] and not text:
            return None, "An active announcement needs text."
        return {"active": v["active"], "level": v["level"], "text": text, "until": until}, None
    # currencies
    cur = v["supported"]
    if not isinstance(cur, list) or not cur or len(cur) > MAX_CURRENCIES or not all(isinstance(c, str) and CURRENCY.match(c) for c in cur):
        return None, "supported must be 1 to 20 three-letter upper-case codes such as KES."
    cur = list(dict.fromkeys(cur))
    if v["default"] not in cur:
        return None, "default must be one of the supported currencies."
    return {"supported": cur, "default": v["default"]}, None


def announcement_visible(a: dict, today: date) -> bool:
    if not a.get("active") or not a.get("text"):
        return False
    until = a.get("until")
    return not until or today <= date.fromisoformat(until)


def flag_problems(key: str, rollout_pct: object, allow: object, deny: object, description: object) -> list[str]:
    out = []
    if not isinstance(key, str) or not FLAG_KEY.match(key):
        out.append("The key must be 3 to 40 characters: lower-case letters, digits and underscores, starting with a letter.")
    if isinstance(rollout_pct, bool) or not isinstance(rollout_pct, int) or not 0 <= rollout_pct <= 100:
        out.append("rollout_pct must be a whole number from 0 to 100.")
    for name, lst in (("allow_tenants", allow), ("deny_tenants", deny)):
        if not isinstance(lst, list) or len(lst) > MAX_LISTED or not all(isinstance(x, str) and UUID_RE.match(x) for x in lst):
            out.append(f"{name} must be a list of up to {MAX_LISTED} shop ids.")
    if not isinstance(description, str) or len(description) > 200:
        out.append("The description must be text of at most 200 characters.")
    return out


def bucket(key: str, tenant_id: str) -> int:
    """A stable 0..99 position for this shop and flag, so a rollout never flips a shop back and forth."""
    return int(hashlib.sha256(f"{key}:{tenant_id}".encode()).hexdigest()[:8], 16) % 100


def flag_on(key: str, enabled: bool, rollout_pct: int, allow: list[str], deny: list[str], tenant_id: str) -> bool:
    """Order: switched off means off for everyone (the kill switch); then the deny list; then the allow list; then the percentage."""
    if not enabled or tenant_id in deny:
        return False
    if tenant_id in allow:
        return True
    return bucket(key, tenant_id) < rollout_pct
