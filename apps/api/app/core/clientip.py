"""Who is really calling. Behind a proxy the TCP peer is the proxy, so rate limits keyed on it would treat every shopper
as one visitor. X-Forwarded-For is trusted only as far as TRUSTED_PROXY_HOPS says: the number of proxies the platform
puts in front of the API, each appending the address it saw. With 0 (the default) the header is ignored entirely, so
nobody can dodge a limit by sending a header the API was never behind a proxy to receive."""

def pick_client_ip(forwarded_for: str | None, peer: str | None, hops: int) -> str:
    """The address appended by the outermost trusted proxy: the `hops`-th entry from the right of X-Forwarded-For.
    Falls back to the peer when untrusted, missing or shorter than expected (never raises)."""
    if hops > 0 and forwarded_for:
        parts = [p.strip() for p in forwarded_for.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops][:64]
    return (peer or "unknown")[:64]
