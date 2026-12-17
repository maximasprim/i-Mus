"""Pure rules for a shop's homepage layout, menus and image slots. Data, never code: a shop picks reusable sections and fills
in text; there is no custom HTML, CSS or script. Links may only go inside the shop (a path) or to https addresses."""
import re

from app.site.rules import safe_href

SECTION_TYPES = ("featured_products", "banner", "text", "all_products")
MAX_SECTIONS, MAX_FEATURED, MAX_NAV, MAX_FOOTER = 8, 12, 6, 8
LIMITS = {"headline": 80, "subline": 200, "button_label": 30, "title": 60, "banner": 200, "heading": 80, "body": 600, "label": 24, "seo_title": 70, "seo_description": 160}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TAGS = re.compile(r"<[^>]*>")
_WS = re.compile(r"\s+")

# Image slots a shop can fill. Sizes are caps in bytes; the type comes from the file's own bytes.
IMAGE_KINDS = {
    "favicon": {"max_bytes": 256 * 1024, "label": "Favicon (the small icon in the browser tab)"},
    "social": {"max_bytes": 1024 * 1024, "label": "Sharing image (shown when your shop is shared on WhatsApp or social media)"},
    "hero": {"max_bytes": 2 * 1024 * 1024, "label": "Homepage banner picture"},
}

DEFAULT_LAYOUT: dict = {"hero": None, "sections": [{"type": "all_products", "title": ""}], "nav": [], "footer_links": [], "seo_title": "", "seo_description": ""}


def _t(v: object, limit: int) -> str | None:
    if v is None:
        return ""
    if not isinstance(v, str):
        return None
    t = _WS.sub(" ", _TAGS.sub(" ", v)).strip()
    return t if len(t) <= limit else None


def _link(item: object, what: str, errs: list[str]) -> dict | None:
    if not isinstance(item, dict):
        errs.append(f"{what} is not valid.")
        return None
    label, href = _t(item.get("label"), LIMITS["label"]), safe_href(item.get("href"))
    if not label or not href:
        errs.append(f"{what} needs a label (up to {LIMITS['label']} characters) and a link inside the shop (like /pages/about) or starting with https://.")
        return None
    return {"label": label, "href": href}


def validate(obj: object) -> tuple[dict | None, list[str]]:
    if not isinstance(obj, dict):
        return None, ["The layout must be an object."]
    errs: list[str] = []
    unknown = sorted(set(obj) - set(DEFAULT_LAYOUT))
    if unknown:
        errs.append("Unknown settings: " + ", ".join(unknown))
    out: dict = {"hero": None, "sections": [], "nav": [], "footer_links": [], "seo_title": "", "seo_description": ""}

    hero = obj.get("hero")
    if hero not in (None, {}):
        if not isinstance(hero, dict):
            errs.append("The banner is not valid.")
        else:
            h = _t(hero.get("headline"), LIMITS["headline"])
            sub = _t(hero.get("subline"), LIMITS["subline"])
            label = _t(hero.get("button_label"), LIMITS["button_label"])
            href = hero.get("button_href")
            if not h:
                errs.append(f"The banner needs a headline (up to {LIMITS['headline']} characters).")
            if sub is None:
                errs.append(f"The banner text can be at most {LIMITS['subline']} characters.")
            if label is None:
                errs.append(f"The banner button label can be at most {LIMITS['button_label']} characters.")
            clean_href = safe_href(href) if href not in (None, "") else ""
            if clean_href is None:
                errs.append("The banner button must link inside the shop or to an https:// address.")
            if label and not clean_href:
                errs.append("A banner button needs a link.")
            if h and sub is not None and label is not None and clean_href is not None:
                out["hero"] = {"headline": h, "subline": sub, "button_label": label if clean_href else "", "button_href": clean_href or ""}

    sections = obj.get("sections", [])
    if not isinstance(sections, list) or len(sections) > MAX_SECTIONS:
        errs.append(f"A homepage can have at most {MAX_SECTIONS} sections.")
        sections = []
    for i, s in enumerate(sections, start=1):
        if not isinstance(s, dict) or s.get("type") not in SECTION_TYPES:
            errs.append(f"Section {i} must be one of: " + ", ".join(SECTION_TYPES) + ".")
            continue
        kind = s["type"]
        if kind in ("featured_products", "all_products"):
            title = _t(s.get("title"), LIMITS["title"])
            if title is None:
                errs.append(f"Section {i}: the title can be at most {LIMITS['title']} characters.")
                continue
            item: dict = {"type": kind, "title": title}
            if kind == "featured_products":
                slugs = s.get("product_slugs", [])
                if not isinstance(slugs, list) or len(slugs) > MAX_FEATURED or not all(isinstance(x, str) and SLUG_RE.match(x) and len(x) <= 120 for x in slugs):
                    errs.append(f"Section {i}: list up to {MAX_FEATURED} product addresses (letters, numbers and hyphens).")
                    continue
                if not slugs:
                    errs.append(f"Section {i}: choose at least one featured product.")
                    continue
                item["product_slugs"] = list(dict.fromkeys(slugs))
            out["sections"].append(item)
        elif kind == "banner":
            text, label = _t(s.get("text"), LIMITS["banner"]), _t(s.get("label"), LIMITS["label"])
            href = safe_href(s.get("href")) if s.get("href") not in (None, "") else ""
            if not text or label is None or href is None or (label and not href):
                errs.append(f"Section {i}: a promotional banner needs text (up to {LIMITS['banner']} characters); a button needs both a label and a valid link.")
                continue
            out["sections"].append({"type": "banner", "text": text, "label": label if href else "", "href": href or ""})
        else:  # text
            heading, body = _t(s.get("heading"), LIMITS["heading"]), _t(s.get("body"), LIMITS["body"])
            if heading is None or body is None or not (heading or body):
                errs.append(f"Section {i}: a text block needs a heading or text (heading up to {LIMITS['heading']}, text up to {LIMITS['body']} characters).")
                continue
            out["sections"].append({"type": "text", "heading": heading, "body": body})

    for key, cap in (("nav", MAX_NAV), ("footer_links", MAX_FOOTER)):
        raw = obj.get(key, [])
        if not isinstance(raw, list) or len(raw) > cap:
            errs.append(f"At most {cap} {'menu' if key == 'nav' else 'footer'} links.")
            continue
        for n, it in enumerate(raw, start=1):
            link = _link(it, f"{'Menu' if key == 'nav' else 'Footer'} link {n}", errs)
            if link:
                out[key].append(link)

    for key in ("seo_title", "seo_description"):
        v = _t(obj.get(key), LIMITS[key])
        if v is None:
            errs.append(f"The {key.replace('_', ' ')} can be at most {LIMITS[key]} characters.")
        else:
            out[key] = v
    return (None, errs) if errs else (out, [])


def image_problem(kind: str, data: bytes, sniffed: str | None) -> str | None:
    spec = IMAGE_KINDS.get(kind)
    if spec is None:
        return "Unknown image slot."
    if not data:
        return "The file is empty."
    if len(data) > spec["max_bytes"]:
        return f"This image can be at most {spec['max_bytes'] // 1024} KB."
    if sniffed is None:
        return "Only PNG, JPEG, WebP or GIF images are accepted."
    return None
