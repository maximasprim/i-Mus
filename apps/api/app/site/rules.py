"""Rules for the public marketing site's editable content and sales inquiries. Pure functions: standard library only."""
import re

BASE_KEYS = ("home", "features", "solutions", "ai", "marketplace", "integrations", "security", "about", "help", "contact", "terms", "privacy", "cookies")
# Each page also has a Swahili version stored under "sw_<key>".
KEYS = BASE_KEYS + tuple(f"sw_{k}" for k in BASE_KEYS)
LIMITS = {"title": 120, "intro": 600, "heading": 120, "body": 3000, "bullet": 200, "label": 40}
MAX_SECTIONS, MAX_BULLETS = 20, 12
_TAGS = re.compile(r"<[^>]*>")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s-]{6,18}$")


def _text(v: object, limit: int) -> str:
    return _TAGS.sub("", str(v or "")).replace("\r", "").strip()[:limit]


def safe_href(href: object) -> str | None:
    """Only links inside this site, or https links. Never javascript:, data: or protocol-relative URLs."""
    h = str(href or "").strip()
    if re.match(r"^/(?!/)[A-Za-z0-9/_\-#?=&.]*$", h) or re.match(r"^https://[A-Za-z0-9.\-]+(?:/[A-Za-z0-9/_\-#?=&.%]*)?$", h):
        return h[:300]
    return None


def validate_page(obj: object) -> tuple[dict | None, list[str]]:
    """Clean a page: {title, intro, sections: [{heading, body, bullets}], cta?: {label, href}}. Text only; HTML is stripped."""
    if not isinstance(obj, dict):
        return None, ["The page content must be an object."]
    errs: list[str] = []
    title = _text(obj.get("title"), LIMITS["title"])
    if not title:
        errs.append("A page needs a title.")
    raw_sections = obj.get("sections", [])
    if not isinstance(raw_sections, list) or len(raw_sections) > MAX_SECTIONS:
        return None, [f"A page can have at most {MAX_SECTIONS} sections."]
    sections = []
    for i, s in enumerate(raw_sections, start=1):
        if not isinstance(s, dict):
            errs.append(f"Section {i} is not valid.")
            continue
        bullets_in = s.get("bullets", [])
        if not isinstance(bullets_in, list) or len(bullets_in) > MAX_BULLETS:
            errs.append(f"Section {i} can have at most {MAX_BULLETS} bullets.")
            continue
        heading, body = _text(s.get("heading"), LIMITS["heading"]), _text(s.get("body"), LIMITS["body"])
        bullets = [b for b in (_text(x, LIMITS["bullet"]) for x in bullets_in) if b]
        if not heading and not body and not bullets:
            errs.append(f"Section {i} is empty.")
            continue
        sections.append({"heading": heading, "body": body, "bullets": bullets})
    clean: dict = {"title": title, "intro": _text(obj.get("intro"), LIMITS["intro"]), "sections": sections}
    cta = obj.get("cta")
    if cta not in (None, {}):
        href = safe_href(cta.get("href")) if isinstance(cta, dict) else None
        label = _text(cta.get("label"), LIMITS["label"]) if isinstance(cta, dict) else ""
        if not href or not label:
            errs.append("The button needs a label and a link inside this site or starting with https://.")
        else:
            clean["cta"] = {"label": label, "href": href}
    return (None, errs) if errs else (clean, [])


def validate_inquiry(data: dict) -> tuple[dict | None, list[str]]:
    errs: list[str] = []
    name, company = _text(data.get("name"), 120), _text(data.get("company"), 160)
    email = str(data.get("email") or "").strip().lower()
    phone = str(data.get("phone") or "").strip()
    message = _text(data.get("message"), 3000)
    if len(name) < 2:
        errs.append("Enter your name.")
    if not EMAIL_RE.match(email) or len(email) > 254:
        errs.append("Enter a valid email address.")
    if phone and not PHONE_RE.match(phone):
        errs.append("Enter a valid phone number or leave it empty.")
    if len(message) < 10:
        errs.append("Tell us a little about what you need (at least 10 characters).")
    if errs:
        return None, errs
    return {"name": name, "email": email, "phone": phone or None, "company": company or None, "message": message}, []
