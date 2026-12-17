"""Pure rules for the Marketing Assistant. It only drafts text. Nothing is sent or published, and every draft that makes
a claim the shop did not supply (a price, a percentage, "free delivery", "organic"...) is removed before the shop sees it."""

import re

from app.ai.rules import clean_generated

# kind -> {label, max drafts, max body length, needs products, whether an email-style subject is expected}
KINDS: dict[str, dict] = {
    "campaign_ideas": {"label": "Campaign ideas", "drafts": 5, "body": 500},
    "product_promo": {"label": "Product promotion copy", "drafts": 3, "body": 600, "products": 1},
    "social_captions": {"label": "Social media captions", "drafts": 5, "body": 280},
    "email": {"label": "Email campaign", "drafts": 2, "body": 1500, "subject": True},
    "sms": {"label": "SMS message", "drafts": 3, "body": 160},
    "whatsapp": {"label": "WhatsApp message", "drafts": 3, "body": 600},
    "cart_recovery": {"label": "Abandoned-cart message", "drafts": 2, "body": 300},
    "promo_calendar": {"label": "Promotional calendar", "drafts": 1, "body": 2500},
    "bundles": {"label": "Product bundles", "drafts": 4, "body": 400, "products": 2},
    "segmentation": {"label": "Customer segment ideas", "drafts": 4, "body": 500},
}
SEGMENTS = ("prospect", "new", "repeat", "lapsed")
TONES = {"friendly": "warm and friendly", "professional": "clear and professional", "playful": "light and playful"}
MESSAGE_KINDS = ("email", "sms", "whatsapp", "cart_recovery")

_PLACEHOLDER = re.compile(r"\{[^{}]{0,40}\}")
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")
_MONEY = re.compile(r"(?i)\b(?:kes|ksh|kshs|sh)\.?\s?(\d[\d,]*(?:\.\d+)?)")
_DIGITS = re.compile(r"\d[\d,]*\.?\d*")
# Words that promise something the shop must have said first.
_CLAIM_WORDS = ("free", "guarantee", "guaranteed", "certified", "organic", "halal", "cheapest", "lowest price", "best price", "money back", "refund", "% off", "discount")


def _norm_numbers(text: str) -> set[str]:
    out = set()
    for m in _DIGITS.findall(text):
        n = m.replace(",", "").rstrip(".")
        if n:
            out.add(n)
            if "." in n:
                out.add(n.rstrip("0").rstrip("."))
    return out


def _pct(m: str) -> float:
    return float(m.replace(" ", "").rstrip("%"))


def _amount(m: str) -> float:
    return float(m.replace(",", ""))


def unsourced_claims(text: str, facts: str) -> list[str]:
    """What this draft claims that the shop's own facts do not contain: percentages, money amounts, 3+ digit figures
    and promise words. Facts are what the shop typed (offer, goal) plus product names and prices."""
    known, low = _norm_numbers(facts), facts.lower()
    pct_known = {_pct(m) for m in _PERCENT.findall(facts)}
    money_known = {_amount(m) for m in _MONEY.findall(facts)}
    bad = []
    for m in _PERCENT.findall(text):
        if _pct(m) not in pct_known:  # a "20" in a date must not make "20%" look sourced
            bad.append(m)
    for m in _MONEY.findall(text):
        if _amount(m) not in money_known:
            bad.append("KES " + m)
    for n in sorted(_norm_numbers(text)):
        if len(n.replace(".", "")) >= 3 and n not in known and not any(n in b for b in bad):
            bad.append(n)
    tl = text.lower()
    for w in _CLAIM_WORDS:
        if re.search(rf"\b{re.escape(w)}\b" if w[0].isalpha() and w[-1].isalpha() else re.escape(w), tl) and w not in low:
            bad.append(w)
    return bad


def _body(v: object, limit: int) -> str | None:
    t = clean_generated(v, limit + 1, multiline=True)  # one extra character so "too long" is detectable
    if not t or len(t) > limit:
        return None
    return _PLACEHOLDER.sub(lambda m: m.group(0) if m.group(0) == "{name}" else "", t).strip() or None


def validate_drafts(obj: object, kind: str, facts: str, product_names: list[str]) -> tuple[dict | None, str | None]:
    """The model's JSON -> {"drafts": [...], "removed": n}. Unusable or over-claiming drafts are dropped, not repaired.
    (None, reason) only when nothing usable is left."""
    spec = KINDS.get(kind)
    if spec is None or not isinstance(obj, dict) or not isinstance(obj.get("drafts"), list):
        return None, "No drafts in the reply."
    allowed = {n.lower() for n in product_names}
    kept, removed = [], 0
    for raw in obj["drafts"][: spec["drafts"] + 3]:
        if not isinstance(raw, dict):
            removed += 1
            continue
        title = clean_generated(raw.get("title"), 100)
        body = _body(raw.get("body"), spec["body"])
        subject = clean_generated(raw.get("subject"), 100) if spec.get("subject") else None
        if not title or not body or (spec.get("subject") and not subject):
            removed += 1
            continue
        draft = {"title": title, "body": body}
        if subject:
            draft["subject"] = subject
        if kind == "bundles":
            items = [i for i in (clean_generated(x, 80) for x in (raw.get("products") if isinstance(raw.get("products"), list) else [])) if i]
            if len(items) < 2 or any(i.lower() not in allowed for i in items):
                removed += 1  # a bundle may only contain products the shop picked
                continue
            draft["products"] = items[:5]
        if kind == "segmentation":
            seg = clean_generated(raw.get("segment"), 20)
            if not seg or seg.lower() not in SEGMENTS:
                removed += 1
                continue
            draft["segment"] = seg.lower()
        text = " ".join([title, body, subject or ""])
        if unsourced_claims(text, facts):
            removed += 1
            continue
        kept.append(draft)
        if len(kept) >= spec["drafts"]:
            break
    if not kept:
        return None, "Every draft was unusable or made claims that were not in your facts."
    return {"drafts": kept, "removed": removed}, None
