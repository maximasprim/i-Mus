"""Rules for a shop's own pages (about, shipping, returns...). Pure: reuses the site page validator (text only, HTML stripped)."""
from app.site.rules import validate_page

KEYS = ("about", "shipping", "returns", "privacy", "terms", "contact")
LABELS = {"about": "About us", "shipping": "Shipping", "returns": "Returns and refunds", "privacy": "Privacy", "terms": "Terms of sale", "contact": "Contact"}


def validate(key: str, obj: object) -> tuple[dict | None, list[str]]:
    if key not in KEYS:
        return None, ["Unknown page."]
    return validate_page(obj)
