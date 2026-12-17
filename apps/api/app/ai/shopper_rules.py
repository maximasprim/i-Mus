"""Pure rules for the shopper assistant. The model only turns a request into search filters; matching, prices and
stock come from the shop's own catalogue, so it cannot invent a product, price or availability. No database here."""

import re

from app.ai.rules import clean_generated

MAX_KEYWORDS = 5
MAX_OPTIONS = 3
MAX_RESULTS = 6
MAX_PRICE_SHILLINGS = 10_000_000


def _shillings_to_minor(v: object) -> int | None | bool:
    """None when absent; False when unusable. Accepts a number or a numeric string, in shillings."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return False
    if isinstance(v, str):
        v = v.replace(",", "").strip()
        if not re.fullmatch(r"\d+(\.\d{1,2})?", v):
            return False
        v = float(v)
    if not isinstance(v, (int, float)) or v < 0 or v > MAX_PRICE_SHILLINGS:
        return False
    return int(round(v * 100))


def validate_filters(obj: object) -> tuple[dict | None, str | None]:
    """The model's JSON -> a safe filter set; or (None, reason). An empty search is refused so the assistant
    never answers a request it did not understand by listing the whole shop."""
    if not isinstance(obj, dict):
        return None, "Not an object."
    kws = []
    raw = obj.get("keywords")
    for k in raw if isinstance(raw, list) else []:
        t = clean_generated(k, 40)
        if t and t.lower() not in kws:
            kws.append(t.lower())
    kws = kws[:MAX_KEYWORDS]
    lo, hi = _shillings_to_minor(obj.get("min_price")), _shillings_to_minor(obj.get("max_price"))
    if lo is False or hi is False:
        return None, "Bad price."
    if lo is not None and hi is not None and lo > hi:
        return None, "Minimum price is above the maximum."
    options: dict[str, str] = {}
    raw_o = obj.get("options")
    for name, value in (raw_o.items() if isinstance(raw_o, dict) else []):
        n, v = clean_generated(name, 40), clean_generated(value if isinstance(value, str) else str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None, 40)
        if n and v and len(options) < MAX_OPTIONS:
            options[n.lower()] = v.lower()
    unsupported = [t for t in (clean_generated(u, 80) for u in (obj.get("unsupported") if isinstance(obj.get("unsupported"), list) else [])) if t][:3]
    in_stock = obj.get("in_stock_only") is not False  # default on: never recommend what cannot be bought
    if not kws and not options and lo is None and hi is None:
        return None, "Nothing to search for."
    return {"keywords": kws, "min_price_minor": lo, "max_price_minor": hi, "options": options, "in_stock_only": in_stock, "unsupported": unsupported}, None


def _text(p: dict) -> str:
    attrs = " ".join(f"{k} {v}" for k, v in (p.get("attributes") or {}).items())
    return f"{p['name']} {p.get('description', '')} {attrs}".lower()


def match(products: list[dict], f: dict, limit: int = MAX_RESULTS) -> list[dict]:
    """products: {name, slug, description, attributes, price_minor, available (None = untracked), variants:[{options, price_minor, available}]}.
    Returns the best matches with the price/availability to show (the cheapest variant that satisfies the filters)."""
    out = []
    for p in products:
        text = _text(p)
        hits = sum(1 for k in f["keywords"] if k in text)
        if f["keywords"] and hits == 0:
            continue
        candidates = p.get("variants") or [{"options": {}, "price_minor": p["price_minor"], "available": p.get("available")}]
        ok = []
        for v in candidates:
            vo = {str(a).lower(): str(b).lower() for a, b in (v.get("options") or {}).items()}
            if any(vo.get(n) != val for n, val in f["options"].items()):
                continue
            if f["min_price_minor"] is not None and v["price_minor"] < f["min_price_minor"]:
                continue
            if f["max_price_minor"] is not None and v["price_minor"] > f["max_price_minor"]:
                continue
            if f["in_stock_only"] and v.get("available") is not None and v["available"] <= 0:
                continue
            ok.append(v)
        if not ok:
            continue
        best = min(ok, key=lambda v: v["price_minor"])
        out.append({"slug": p["slug"], "name": p["name"], "price_minor": best["price_minor"], "from_price": len(ok) > 1 and any(v["price_minor"] != best["price_minor"] for v in ok),
                    "in_stock": best.get("available") is None or best["available"] > 0, "score": hits})
    out.sort(key=lambda r: (-r["score"], r["price_minor"], r["name"]))
    return out[:limit]
