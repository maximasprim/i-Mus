"""Pure variant rules (no database, no framework). A variant is one buyable combination of option values,
for example {"Size": "M", "Colour": "Red"}, with its own SKU, optional price and its own stock."""

import re

MAX_OPTIONS = 3          # e.g. Size, Colour, Material
MAX_VALUES = 20          # values per option
MAX_VARIANTS = 100       # combinations per product
_WS = re.compile(r"\s+")


def clean(text: object) -> str:
    return _WS.sub(" ", str(text or "")).strip()


def normalize_options(options: object) -> tuple[dict[str, str] | None, str | None]:
    """Returns (cleaned {name: value}, problem). Names and values are trimmed; names must be unique ignoring case."""
    if not isinstance(options, dict) or not options:
        return None, "Choose at least one option such as Size or Colour."
    if len(options) > MAX_OPTIONS:
        return None, f"A product can have at most {MAX_OPTIONS} options."
    out: dict[str, str] = {}
    seen: set[str] = set()
    for name, value in options.items():
        n, v = clean(name), clean(value)
        if not n or not v:
            return None, "Every option needs a name and a value."
        if len(n) > 40 or len(v) > 60:
            return None, "Option names and values are limited to 40 and 60 characters."
        if n.lower() in seen:
            return None, f"Option '{n}' is listed twice."
        seen.add(n.lower())
        out[n] = v
    return out, None


def combo_key(options: dict[str, str]) -> str:
    """Order- and case-insensitive identity of a combination, used to refuse duplicates."""
    return "|".join(f"{k.lower()}={v.lower()}" for k, v in sorted(options.items(), key=lambda kv: kv[0].lower()))


def label(options: dict[str, str]) -> str:
    return " / ".join(options.values())


def consistent_names(existing: list[dict[str, str]], new: dict[str, str]) -> str | None:
    """Every variant of a product must use the same option names, or the storefront picker cannot work."""
    if not existing:
        return None
    want = {k.lower() for k in existing[0]}
    if {k.lower() for k in new} != want:
        return "Every variant of this product must use the same options: " + ", ".join(existing[0])
    return None


def duplicate(existing: list[dict[str, str]], new: dict[str, str]) -> bool:
    key = combo_key(new)
    return any(combo_key(o) == key for o in existing)


def price_for(product_price_minor: int, variant_price_minor: int | None) -> int:
    """A variant without its own price sells at the product price."""
    return product_price_minor if variant_price_minor is None else variant_price_minor


def price_problem(price_minor: object) -> str | None:
    if price_minor is None:
        return None
    if isinstance(price_minor, bool) or not isinstance(price_minor, int) or price_minor < 0 or price_minor > 100_000_000:
        return "Price must be a whole number of minor units, zero or more."
    return None


def pick(variants: list[dict], chosen: dict | None) -> dict | None:
    """Finds the active variant matching the shopper's choice (case-insensitive); None if absent or ambiguous."""
    if not chosen:
        return None
    want = combo_key({clean(k): clean(v) for k, v in chosen.items()})
    hits = [v for v in variants if v.get("is_active", True) and combo_key(v["options"]) == want]
    return hits[0] if len(hits) == 1 else None


def option_matrix(variants: list[dict]) -> dict[str, list[str]]:
    """{option name: values in first-seen order} for the storefront picker, active variants only."""
    out: dict[str, list[str]] = {}
    for v in variants:
        if not v.get("is_active", True):
            continue
        for k, val in v["options"].items():
            vals = out.setdefault(k, [])
            if val not in vals:
                vals.append(val)
    return out
