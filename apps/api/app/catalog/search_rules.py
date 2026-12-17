"""Rules for shop search. Pure functions: standard library only."""
import difflib
import re

SORTS = ("relevance", "newest", "price_asc", "price_desc", "name", "popular", "rating")
MAX_TOKENS = 6
MAX_ATTR_FILTERS = 5
MAX_PRICE_MINOR = 2_000_000_000
_WORD = re.compile(r"[a-z0-9]+")
ATTR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


def tokens(q: object) -> list[str]:
    """Lower-case words of a search phrase (letters and digits only), at most six. 'Fresh, Tomatoes!' -> ['fresh', 'tomatoes']."""
    words = _WORD.findall(str(q or "").lower())
    seen: list[str] = []
    for w in words:
        if w not in seen:
            seen.append(w)
    return seen[:MAX_TOKENS]


def escape_like(s: str, esc: str = "\\") -> str:
    """Makes % and _ in a visitor's text mean themselves inside a LIKE pattern."""
    return s.replace(esc, esc + esc).replace("%", esc + "%").replace("_", esc + "_")


def pick_sort(sort: object, has_query: bool) -> str:
    if sort in SORTS and (sort != "relevance" or has_query):
        return str(sort)
    return "relevance" if has_query else "newest"


def price_problem(min_minor: int | None, max_minor: int | None) -> str | None:
    for v in (min_minor, max_minor):
        if v is not None and not (0 <= v <= MAX_PRICE_MINOR):
            return "Prices must be between 0 and 2,000,000,000 (in cents)."
    if min_minor is not None and max_minor is not None and min_minor > max_minor:
        return "The lowest price must not be above the highest price."
    return None


def parse_attr_filters(raw: list[str] | None) -> tuple[list[tuple[str, str]], str | None]:
    """['grade:A', 'colour:Red'] -> [('grade', 'a'), ('colour', 'red')]. Values are compared in lower case."""
    out: list[tuple[str, str]] = []
    for item in raw or []:
        code, sep, value = str(item).partition(":")
        code, value = code.strip().lower(), value.strip().lower()
        if not sep or not ATTR_CODE_RE.match(code) or not value or len(value) > 120:
            return [], "A filter must look like code:value."
        out.append((code, value))
    if len(out) > MAX_ATTR_FILTERS:
        return [], f"Use at most {MAX_ATTR_FILTERS} attribute filters."
    return out, None


def vocabulary(texts: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for t in texts:
        for w in _WORD.findall(str(t).lower()):
            if len(w) >= 3:
                seen[w] = None
    return list(seen)


def did_you_mean(q: object, vocab: list[str]) -> str | None:
    """Fixes small typos using words the shop really uses. None when nothing needs fixing or nothing is close enough."""
    words = tokens(q)
    if not words or not vocab:
        return None
    fixed, changed = [], False
    known = set(vocab)
    for w in words:
        if w in known or len(w) < 4:
            fixed.append(w)
            continue
        close = difflib.get_close_matches(w, vocab, n=1, cutoff=0.75)
        if close:
            fixed.append(close[0])
            changed = True
        else:
            fixed.append(w)
    return " ".join(fixed) if changed else None
