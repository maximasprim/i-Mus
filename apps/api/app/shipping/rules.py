"""Pure shipping rules (no database, no framework): which zone serves a county and what delivery costs."""

KENYA_COUNTIES = (
    "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo-Marakwet", "Embu", "Garissa", "Homa Bay", "Isiolo", "Kajiado",
    "Kakamega", "Kericho", "Kiambu", "Kilifi", "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale", "Laikipia", "Lamu",
    "Machakos", "Makueni", "Mandera", "Marsabit", "Meru", "Migori", "Mombasa", "Murang'a", "Nairobi", "Nakuru",
    "Nandi", "Narok", "Nyamira", "Nyandarua", "Nyeri", "Samburu", "Siaya", "Taita-Taveta", "Tana River",
    "Tharaka-Nithi", "Trans Nzoia", "Turkana", "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",
)


def _key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


_BY_KEY = {_key(c): c for c in KENYA_COUNTIES}
_BY_KEY[_key("Elgeyo Marakwet")] = "Elgeyo-Marakwet"
_BY_KEY[_key("Taita Taveta")] = "Taita-Taveta"
_BY_KEY[_key("Tharaka Nithi")] = "Tharaka-Nithi"
_BY_KEY[_key("Transnzoia")] = "Trans Nzoia"
_BY_KEY[_key("Muranga")] = "Murang'a"


def normalize_county(name: str | None) -> str | None:
    """The canonical county name for whatever the shopper or owner typed, or None if it is not a Kenyan county."""
    return _BY_KEY.get(_key(name)) if name else None


def counties_problem(counties: list[str]) -> str | None:
    if not counties:
        return "Choose at least one county."
    unknown = [c for c in counties if normalize_county(c) is None]
    if unknown:
        return f"Not a Kenyan county: {', '.join(unknown)}."
    canon = [normalize_county(c) for c in counties]
    if len(set(canon)) != len(canon):
        return "A county is listed twice."
    return None


def match_zone(zones: list[dict], county: str | None) -> dict | None:
    """First active zone that serves `county`. Zones are dicts with `counties`, `is_active` and `position`."""
    target = normalize_county(county)
    if target is None:
        return None
    for z in sorted(zones, key=lambda z: (z.get("position", 0), z.get("name", ""))):
        if z.get("is_active", True) and target in {normalize_county(c) for c in z["counties"]}:
            return z
    return None


def fee_for(zone: dict, subtotal_minor: int) -> int:
    """Delivery fee for a zone: free once the goods reach the zone's free-delivery threshold."""
    free_over = zone.get("free_over_minor")
    if free_over is not None and subtotal_minor >= free_over:
        return 0
    return int(zone["fee_minor"])


def overlap(zones: list[dict], counties: list[str], ignore_id: str | None = None) -> list[str]:
    """Counties already served by another active zone (a county should have one price)."""
    mine = {normalize_county(c) for c in counties}
    taken: set[str] = set()
    for z in zones:
        if z.get("is_active", True) and str(z.get("id")) != ignore_id:
            taken |= {normalize_county(c) for c in z["counties"]}
    return sorted(c for c in mine & taken if c)
