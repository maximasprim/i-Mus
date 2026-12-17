"""Who may call the M-Pesa callback. Safaricom does not sign callbacks, so there is no signature to check; these are the
two things we can do instead. Pure functions, no framework."""
import hashlib
import hmac
import ipaddress


def tenant_secret(master: str, tenant_id) -> str:
    """Per-shop secret for the callback URL. Derived (not stored) so a leaked URL for one shop cannot be used for another."""
    return hmac.new(master.encode(), f"mpesa-callback:{tenant_id}".encode(), hashlib.sha256).hexdigest()[:40]


def secret_ok(master: str, tenant_id, presented: str) -> bool:
    if not master:
        return False
    return hmac.compare_digest(tenant_secret(master, tenant_id), presented or "")


def ip_allowed(ip: str, allowlist_csv: str) -> bool:
    """True when no allowlist is configured (the check is off) or the address falls in one of the listed IPs/CIDR ranges.
    Malformed entries are ignored; a malformed or unknown caller address is refused when a list is set."""
    entries = [e.strip() for e in (allowlist_csv or "").split(",") if e.strip()]
    if not entries:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for e in entries:
        try:
            if addr in ipaddress.ip_network(e, strict=False):
                return True
        except ValueError:
            continue
    return False
