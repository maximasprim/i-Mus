"""Search-engine text for a product: title, description, tags and keywords. Pure functions; plain text only."""
import re

TITLE_MAX, DESC_MAX = 70, 160
TAGS_MAX, TAG_LEN = 10, 30
KEYWORDS_MAX, KEYWORD_LEN = 15, 40
_TAGS = re.compile(r"<[^>]*>")


def _text(v: object, limit: int) -> str:
    return re.sub(r"\s+", " ", _TAGS.sub("", str(v or ""))).strip()[:limit]


def clean_list(v: object, count: int, length: int) -> list[str]:
    """Trimmed, de-duplicated (case-insensitive), empty entries dropped. Accepts a list or a comma-separated string."""
    items = v.split(",") if isinstance(v, str) else (v if isinstance(v, list) else [])
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        t = _text(raw, length)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
        if len(out) >= count:
            break
    return out


def clean_title(v: object) -> str | None:
    t = _text(v, TITLE_MAX)
    return t or None


def clean_description(v: object) -> str | None:
    t = _text(v, DESC_MAX)
    return t or None


def clean_tags(v: object) -> list[str]:
    return clean_list(v, TAGS_MAX, TAG_LEN)


def clean_keywords(v: object) -> list[str]:
    return clean_list(v, KEYWORDS_MAX, KEYWORD_LEN)


def page_title(seo_title: str | None, name: str) -> str:
    return (seo_title or name)[:TITLE_MAX]


def page_description(seo_description: str | None, description: str) -> str:
    return (seo_description or _text(description, DESC_MAX))[:DESC_MAX]
