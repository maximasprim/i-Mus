"""Pure rules for the support assistant. Answers may use only articles the shop has approved (FAQs, shipping and
return policies, help text). Retrieval is plain keyword scoring, so which articles reach the model is deterministic
and tenant-scoped. Sensitive or unanswerable questions go to a person. No database here."""

import re

from app.ai import marketing_rules
from app.ai.rules import clean_generated

MAX_ARTICLES_PER_SHOP = 50
TITLE_MAX, BODY_MAX = 120, 4000
TOP_K = 3
MIN_SCORE = 2
STOP = frozenset("a an the and or of to in on at for with is are was were be do does did can could i my me we our you your it this that how what when where which who why please hi hello thanks about have has had if there any from by as".split())

# Questions a bot should not handle on its own. Matched on whole words or phrases, case-insensitive.
SENSITIVE: dict[str, tuple[str, ...]] = {
    "payment": ("charged twice", "double charged", "overcharged", "money taken", "stolen", "fraud", "scam", "unauthorised", "unauthorized", "chargeback"),
    "complaint": ("complaint", "complain", "lawyer", "sue", "police", "legal action", "court", "consumer protection"),
    "safety": ("allergic", "allergy", "sick", "poison", "injured", "injury", "hospital", "expired", "contaminated"),
    "order_problem": ("my order", "wrong item", "damaged", "missing item", "never arrived", "not delivered", "where is my", "refund me", "want a refund"),
    "privacy": ("delete my data", "my personal data", "data protection", "unsubscribe"),
}
ESCALATE_MESSAGE = "I can't answer that one myself. Please leave your details and a person from the shop will get back to you."


def sensitive_reason(question: str) -> str | None:
    q = " " + re.sub(r"[^a-z0-9' ]+", " ", question.lower()) + " "
    for reason, phrases in SENSITIVE.items():
        for p in phrases:
            if f" {p} " in q:
                return reason
    return None


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


def _stem(t: str) -> str:
    for suf in ("ing", "es", "s", "ed"):
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            return t[: -len(suf)]
    return t


def retrieve(question: str, articles: list[dict], k: int = TOP_K) -> list[dict]:
    """articles: {id, title, body}. Title hits count three times a body hit. Below MIN_SCORE means 'no approved answer'."""
    q = {_stem(t) for t in _tokens(question)}
    if not q:
        return []
    scored = []
    for a in articles:
        title, body = {_stem(t) for t in _tokens(a["title"])}, {_stem(t) for t in _tokens(a["body"])}
        score = 3 * len(q & title) + len(q & body)
        if score >= MIN_SCORE:
            scored.append((score, a))
    scored.sort(key=lambda x: (-x[0], x[1]["title"]))
    return [a for _, a in scored[:k]]


def validate_answer(obj: object, sources_text: str) -> tuple[dict | None, str | None]:
    """{"answer": str, "can_answer": bool}. Not answerable or over-claiming -> {"answer": None} so the caller escalates;
    only an unusable shape is an error."""
    if not isinstance(obj, dict):
        return None, "Not an object."
    if obj.get("can_answer") is False:
        return {"answer": None, "reason": "not_covered"}, None
    text = clean_generated(obj.get("answer"), 1200, multiline=True)
    if not text:
        return None, "Empty answer."
    if marketing_rules.unsourced_claims(text, sources_text):
        return {"answer": None, "reason": "unsourced"}, None  # it said something the approved text does not
    return {"answer": text, "reason": None}, None


def validate_article(title: object, body: object) -> tuple[dict | None, list[str]]:
    errs = []
    t = clean_generated(title, TITLE_MAX)
    b = clean_generated(body, BODY_MAX, multiline=True)
    if not t:
        errs.append("Give the article a title.")
    if not b or len(b) < 20:
        errs.append("The article text is too short to be useful (at least 20 characters).")
    return ({"title": t, "body": b}, []) if not errs else (None, errs)


def validate_request(name: object, contact: object, message: object) -> tuple[dict | None, list[str]]:
    errs = []
    n = clean_generated(name, 80)
    m = clean_generated(message, 1000, multiline=True)
    c = clean_generated(contact, 120)
    if not n:
        errs.append("Please tell us your name.")
    if not c:
        errs.append("Please give a phone number or email so we can reply.")
    if not m or len(m) < 5:
        errs.append("Please describe what you need help with.")
    return ({"name": n, "contact": c, "message": m}, []) if not errs else (None, errs)
