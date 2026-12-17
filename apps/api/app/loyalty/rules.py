"""Pure rules for loyalty points and referrals. No database here.
One point is worth one Kenyan shilling when redeemed. Money is in cents (minor units), so a point is POINT_VALUE_MINOR."""
import secrets

POINT_VALUE_MINOR = 100
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I: codes get read out loud and typed
MAX_POINTS = 1_000_000
CODE_VALID_DAYS = 90

DEFAULTS = {
    "enabled": False,
    "earn_pct": 2,                 # percent of the amount paid, given back as points
    "min_redeem_points": 100,
    "referrals_enabled": False,
    "referrer_points": 100,
    "referred_points": 50,
    "referrer_monthly_cap": 10,    # rewards one shopper can earn from referrals per 30 days
}
LIMITS = {"earn_pct": (1, 20), "min_redeem_points": (1, 100_000), "referrer_points": (0, 10_000), "referred_points": (0, 10_000), "referrer_monthly_cap": (1, 100)}


def parse(settings: dict | None) -> dict:
    """The shop's loyalty settings with defaults. Off unless the shop switched it on."""
    raw = (settings or {}).get("loyalty")
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for k, d in DEFAULTS.items():
        v = raw.get(k, d)
        if isinstance(d, bool):
            out[k] = v is True
        elif isinstance(v, int) and not isinstance(v, bool):
            lo, hi = LIMITS[k]
            out[k] = min(max(v, lo), hi)
    return out


def problems(body: dict) -> str | None:
    for k, d in DEFAULTS.items():
        if k not in body:
            return f"{k} is required."
        v = body[k]
        if isinstance(d, bool):
            if not isinstance(v, bool):
                return f"{k} must be true or false."
        else:
            lo, hi = LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                return f"{k} must be a whole number from {lo} to {hi}."
    extra = set(body) - set(DEFAULTS)
    return f"Unknown field: {sorted(extra)[0]}." if extra else None


def earn_points(base_minor: int, earn_pct: int) -> int:
    """Points for an order: earn_pct percent of what was paid for the goods (after discounts, without delivery), in whole shillings, rounded down."""
    if base_minor <= 0:
        return 0
    return base_minor * earn_pct // 100 // POINT_VALUE_MINOR


def claw_back(earned: int, paid_minor: int, refunded_minor: int) -> int:
    """Points to take back for a refund of refunded_minor out of paid_minor: the same share as was refunded, rounded down."""
    if earned <= 0 or paid_minor <= 0 or refunded_minor <= 0:
        return 0
    return min(earned, earned * min(refunded_minor, paid_minor) // paid_minor)


def redeem_problem(points: object, balance: int, minimum: int) -> str | None:
    if isinstance(points, bool) or not isinstance(points, int):
        return "Enter a whole number of points."
    if points < minimum:
        return f"The smallest amount you can redeem is {minimum} points."
    if points > MAX_POINTS:
        return "That is too many points to redeem at once."
    if points > balance:
        return "You do not have that many points."
    return None


def code(prefix: str) -> str:
    return prefix + "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


def mailbox(email: str) -> str:
    """The address without any +tag, lower-cased: x+2@y.co and x@y.co are one mailbox."""
    local, _, domain = email.strip().lower().partition("@")
    return f"{local.split('+')[0]}@{domain}"


def referral_problem(referrer_id: str, referred_id: str, referrer_email: str, referred_email: str, referrer_phone: str | None, referred_phone: str | None) -> str | None:
    """Self-referral checks. Different accounts that share an email's mailbox or a phone number are treated as the same person."""
    if referrer_id == referred_id:
        return "You cannot refer yourself."
    if mailbox(referrer_email) == mailbox(referred_email) or (referrer_phone and referrer_phone == referred_phone):
        return "You cannot refer yourself."
    return None


def under_cap(rewards_last_30_days: int, cap: int) -> bool:
    return rewards_last_30_days < cap
