"""Rules for product reviews. Pure functions: standard library only."""
import re

STATUSES = ("pending", "published", "rejected")
MAX_TITLE = 100
MAX_BODY = 2000
MAX_REPLY = 1000
SORTS = ("newest", "highest", "lowest")


def clean(s: object, limit: int, *, keep_newlines: bool = False) -> str:
    text = str(s or "")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    if keep_newlines:
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    else:
        text = re.sub(r"\s+", " ", text)
    return text.strip()[:limit]


def review_problem(rating: object, title: object, body: object) -> str | None:
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        return "Choose a rating from 1 to 5 stars."
    if len(clean(title, MAX_TITLE + 1)) > MAX_TITLE:
        return f"Keep the title under {MAX_TITLE} characters."
    text = clean(body, MAX_BODY + 1, keep_newlines=True)
    if len(text) > MAX_BODY:
        return f"Keep the review under {MAX_BODY} characters."
    if not text and not clean(title, 1):
        return "Write a few words about the product."
    if re.search(r"https?://|www\.", f"{title} {body}", re.IGNORECASE):
        return "Please leave out web links."
    return None


def display_name(name: object) -> str:
    """'Jane Wanjiru' becomes 'Jane W.' so reviews never show a full name."""
    parts = clean(name, 120).split(" ")
    parts = [p for p in parts if p]
    if not parts:
        return "Customer"
    first = parts[0][:20]
    return f"{first} {parts[1][0].upper()}." if len(parts) > 1 else first


def summarize(ratings: list[int]) -> dict:
    """{'count', 'average' (one decimal, None when empty), 'distribution' {1..5}} from a list of star ratings."""
    dist = {str(n): 0 for n in range(1, 6)}
    good = [r for r in ratings if isinstance(r, int) and 1 <= r <= 5]
    for r in good:
        dist[str(r)] += 1
    avg = round(sum(good) / len(good) + 1e-9, 1) if good else None
    return {"count": len(good), "average": avg, "distribution": dist}


def next_status(auto_publish: bool) -> str:
    return "published" if auto_publish else "pending"


def decision_status(action: object) -> str | None:
    return {"publish": "published", "reject": "rejected"}.get(str(action))


def pick_sort(raw: object) -> str:
    return raw if raw in SORTS else "newest"
