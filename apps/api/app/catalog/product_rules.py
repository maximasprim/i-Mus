"""Rules for the extra product details: barcode, brand, compare-at and cost price, weight and size. Pure functions."""
import re

MAX_WEIGHT_G = 1_000_000_000  # 1,000 tonnes: just a sanity ceiling
MAX_SIDE_MM = 100_000_000
MAX_MONEY = 2_000_000_000  # products columns are 32-bit integers in Postgres
_GTIN_LENGTHS = (8, 12, 13, 14)
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$")


def gtin_valid(digits: str) -> bool:
    """The check digit of an EAN-8, UPC-A, EAN-13 or GTIN-14, which is what a barcode scanner reads."""
    if not digits.isdigit() or len(digits) not in _GTIN_LENGTHS:
        return False
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def barcode_problem(raw: object) -> str | None:
    """None when fine. Numbers of a standard barcode length must have a correct check digit; anything else must be a plain code of 3 to 32 characters."""
    code = str(raw or "").strip()
    if not code:
        return None
    if code.isdigit() and len(code) in _GTIN_LENGTHS:
        return None if gtin_valid(code) else "That barcode number is not valid. Check the digits against the label."
    if not _CODE.match(code):
        return "A barcode or product code uses 3 to 32 letters, numbers, dots, dashes or underscores."
    return None


def clean_barcode(raw: object) -> str | None:
    code = str(raw or "").strip()
    return code.upper() or None


def clean_text(raw: object, limit: int) -> str | None:
    s = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(raw or ""))).strip()[:limit]
    return s or None


def pricing_problems(price_minor: int, compare_at_minor: int | None, cost_minor: int | None) -> list[str]:
    out: list[str] = []
    if compare_at_minor is not None:
        if compare_at_minor < 0 or compare_at_minor > MAX_MONEY:
            out.append("compare_at_price_minor: out of range")
        elif compare_at_minor <= price_minor:
            out.append("compare_at_price_minor: the old price must be higher than the selling price")
    if cost_minor is not None and not 0 <= cost_minor <= MAX_MONEY:
        out.append("cost_price_minor: out of range")
    return out


def size_problems(weight_g: int | None, length_mm: int | None, width_mm: int | None, height_mm: int | None) -> list[str]:
    out: list[str] = []
    if weight_g is not None and not 0 < weight_g <= MAX_WEIGHT_G:
        out.append("weight_grams: must be more than 0")
    for name, v in (("length_mm", length_mm), ("width_mm", width_mm), ("height_mm", height_mm)):
        if v is not None and not 0 < v <= MAX_SIDE_MM:
            out.append(f"{name}: must be more than 0")
    given = [v is not None for v in (length_mm, width_mm, height_mm)]
    if any(given) and not all(given):
        out.append("dimensions: give length, width and height together")
    return out


def margin(price_minor: int, cost_minor: int | None) -> dict | None:
    """What the shop keeps on one sale before other costs. None when the cost is unknown or the price is 0."""
    if cost_minor is None or price_minor <= 0:
        return None
    gain = price_minor - cost_minor
    return {
        "margin_minor": gain,
        "margin_percent": round(gain * 100 / price_minor + 1e-9, 1),
        "markup_percent": round(gain * 100 / cost_minor + 1e-9, 1) if cost_minor > 0 else None,
    }


def discount_percent(price_minor: int, compare_at_minor: int | None) -> int | None:
    """Whole-number 'save N%' for display, only when the old price really is higher."""
    if compare_at_minor is None or compare_at_minor <= price_minor or compare_at_minor <= 0:
        return None
    pct = int((compare_at_minor - price_minor) * 100 / compare_at_minor)
    return pct if pct >= 1 else None


def volume_cm3(length_mm: int | None, width_mm: int | None, height_mm: int | None) -> float | None:
    if None in (length_mm, width_mm, height_mm):
        return None
    return round((length_mm or 0) * (width_mm or 0) * (height_mm or 0) / 1000, 1)
