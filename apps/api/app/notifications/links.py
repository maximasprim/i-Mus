"""Small helpers for text inside emails. Pure apart from reading settings."""
from app.core.config import get_settings


def shop_url(slug: str, path: str = "") -> str:
    d = get_settings().platform_domain.strip().lower()
    scheme = "http" if d.startswith("localhost") else "https"
    return f"{scheme}://{slug}.{d}{path}"


def money(minor: int, currency: str) -> str:
    return f"{currency} {minor // 100:,}.{minor % 100:02d}"
