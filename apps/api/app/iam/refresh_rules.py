"""Refresh-token rules. Pure functions (standard library only).

A refresh token is single use: each use hands back a new one in the same "family". Presenting a token that was already
used means it was copied, so the whole family is ended. A family also has an absolute lifetime, so a stolen device
cannot stay signed in forever."""
from datetime import datetime, timedelta, timezone

IDLE_TTL = timedelta(days=14)       # a token not used for this long stops working
FAMILY_TTL = timedelta(days=60)     # a sign-in ends after this long even if used every day
REUSE_GRACE = timedelta(seconds=10)  # two tabs refreshing at the same moment are not an attack


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # SQLite hands back naive datetimes


def next_expiry(now: datetime, family_started: datetime) -> datetime:
    return min(_aware(now) + IDLE_TTL, _aware(family_started) + FAMILY_TTL)


def judge(*, now: datetime, expires_at: datetime, used_at: datetime | None, revoked_at: datetime | None,
          row_version: int, user_version: int, user_active: bool) -> str:
    """One of: ok, expired, revoked, reuse (end the family), grace (refused but the family is kept), stale, inactive."""
    now = _aware(now)
    if revoked_at is not None:
        return "revoked"
    if not user_active:
        return "inactive"
    if row_version != user_version:
        return "stale"  # the password changed or the person was signed out everywhere
    if now >= _aware(expires_at):
        return "expired"
    if used_at is not None:
        return "grace" if now - _aware(used_at) <= REUSE_GRACE else "reuse"
    return "ok"


def device_label(user_agent: str | None) -> str:
    """A short, human label such as "Chrome on Android" from a browser's User-Agent text. Never raises; unknown becomes "Unknown device"."""
    ua = (user_agent or "")[:300]
    low = ua.lower()
    if not low:
        return "Unknown device"
    if "edg/" in low or "edge/" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "firefox/" in low or "fxios" in low:
        browser = "Firefox"
    elif "chrome/" in low or "crios" in low:
        browser = "Chrome"
    elif "safari/" in low:
        browser = "Safari"
    elif "curl/" in low or "python" in low or "node" in low or "okhttp" in low:
        browser = "Script or app"
    else:
        browser = "Browser"
    if "android" in low:
        system = "Android"
    elif "iphone" in low or "ipad" in low or "ios" in low:
        system = "iOS"
    elif "windows" in low:
        system = "Windows"
    elif "mac os" in low or "macintosh" in low:
        system = "macOS"
    elif "linux" in low or "cros" in low:
        system = "Linux"
    else:
        system = ""
    return f"{browser} on {system}" if system else browser


def sessions_view(rows: list[dict], *, now: datetime, current_family: object = None) -> list[dict]:
    """rows: the newest refresh token of each sign-in: {family_id, user_agent, ip, family_started_at, created_at, expires_at, revoked_at}.
    Returns only sign-ins that are still alive, newest activity first, flagging the one making this request."""
    out = []
    for r in rows:
        if r.get("revoked_at") is not None or _aware(r["expires_at"]) <= _aware(now):
            continue
        out.append({"id": str(r["family_id"]), "device": device_label(r.get("user_agent")), "ip": r.get("ip") or "",
                    "signed_in_at": _aware(r["family_started_at"]).isoformat(), "last_active_at": _aware(r["created_at"]).isoformat(),
                    "current": current_family is not None and str(r["family_id"]) == str(current_family)})
    out.sort(key=lambda x: x["last_active_at"], reverse=True)
    return out
