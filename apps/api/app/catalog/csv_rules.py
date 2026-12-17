"""Product CSV import rules. Pure functions (standard library only): parse, clean and check a pasted or uploaded CSV
and report every problem by spreadsheet row, so a person can fix the file before anything is saved."""
import csv
import io
import re

MAX_CHARS = 1_000_000
MAX_ROWS = 500  # instant import; bigger files go to the background import (BIG_MAX_ROWS)
BIG_MAX_ROWS = 5000
BIG_MAX_CHARS = 5_000_000
MAX_PRICE_MINOR = 2_000_000_000  # products.price_minor is a 32-bit integer in Postgres (about KES 20 million)
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PRICE_RE = re.compile(r"^\d+(?:\.\d{1,2})?$")
_TAGS = re.compile(r"<[^>]*>")
COLUMNS = ("name", "slug", "sku", "price", "description", "status")
ALIASES = {
    "title": "name", "product": "name", "product_name": "name", "product name": "name",
    "price_kes": "price", "price (kes)": "price", "kes": "price", "code": "sku", "description_text": "description",
}
STATUSES = ("draft", "published")


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:120].strip("-")


def _unescape(cell: str) -> str:
    """Our own export prefixes a quote to cells starting with = + - @ so spreadsheets do not run them as formulas; undo that on the way back in."""
    return cell[1:] if len(cell) > 1 and cell[0] == "'" and cell[1] in "=+-@" else cell


def parse_price(raw: str) -> int | None:
    s = re.sub(r"(?i)^kes\s*|^ksh\.?\s*|\s", "", raw.replace(",", ""))
    if not PRICE_RE.match(s):
        return None
    whole, _, frac = s.partition(".")
    minor = int(whole) * 100 + int((frac + "00")[:2])
    return minor if 0 <= minor <= MAX_PRICE_MINOR else None


def _delimiter(first_line: str) -> str:
    counts = {d: first_line.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def parse(text: str, *, max_rows: int = MAX_ROWS, max_chars: int = MAX_CHARS) -> dict:
    """Returns {"rows": [clean rows], "errors": [{"row": n, "message": str}], "problem": str | None}.
    Row numbers match the spreadsheet (the header is row 1). Rows with errors are left out of "rows"."""
    if not isinstance(text, str) or not text.strip():
        return {"rows": [], "errors": [], "problem": "The file is empty."}
    if len(text) > max_chars:
        return {"rows": [], "errors": [], "problem": "The file is too large. Split it into smaller files."}
    text = text.lstrip("﻿")
    first = text.splitlines()[0]
    try:
        reader = csv.reader(io.StringIO(text), delimiter=_delimiter(first))
        records = list(reader)
    except csv.Error:
        return {"rows": [], "errors": [], "problem": "This does not look like a CSV file."}
    header = [ALIASES.get(h.strip().lower(), h.strip().lower()) for h in records[0]]
    unknown = [h for h in header if h and h not in COLUMNS]
    for need in ("name", "price"):
        if need not in header:
            return {"rows": [], "errors": [], "problem": f'The first row must have a "{need}" column. Columns allowed: {", ".join(COLUMNS)}.'}
    if len(set(h for h in header if h)) != len([h for h in header if h]):
        return {"rows": [], "errors": [], "problem": "A column name appears twice in the first row."}
    body = [(n, r) for n, r in enumerate(records[1:], start=2) if any(c.strip() for c in r)]
    if not body:
        return {"rows": [], "errors": [], "problem": "There are no products below the header row."}
    if len(body) > max_rows:
        return {"rows": [], "errors": [], "problem": f"At most {max_rows} products per file. This one has {len(body)}."}

    rows, errors, seen = [], [], set()
    for n, r in body:
        cell = {h: _unescape(r[i].strip()) if i < len(r) else "" for i, h in enumerate(header) if h in COLUMNS}
        errs = []
        name = _TAGS.sub("", cell.get("name", "")).strip()
        if not name or len(name) > 200:
            errs.append("Name is required (up to 200 characters).")
        slug = cell.get("slug", "").lower() or slugify(name)
        if not slug and not name:
            pass  # the missing name is already reported
        elif not slug or len(slug) > 120 or not SLUG_RE.match(slug):
            errs.append("Slug must be lowercase letters, numbers and hyphens (leave it empty to build it from the name).")
        elif slug in seen:
            errs.append(f'Slug "{slug}" is used by an earlier row in this file.')
        price = parse_price(cell.get("price", ""))
        if price is None:
            errs.append("Price must be a number such as 150 or 1250.50.")
        sku = cell.get("sku", "")
        if len(sku) > 80:
            errs.append("SKU is too long (80 characters).")
        description = _TAGS.sub("", cell.get("description", "")).strip()
        if len(description) > 20000:
            errs.append("Description is too long.")
        status = cell.get("status", "").lower() or "draft"
        if status not in STATUSES:
            errs.append("Status must be draft or published.")
        if errs:
            errors.extend({"row": n, "message": m} for m in errs)
            continue
        seen.add(slug)
        rows.append({"row": n, "name": name, "slug": slug, "sku": sku or None, "price_minor": price, "description": description, "status": status})
    out = {"rows": rows, "errors": errors, "problem": None}
    if unknown:
        out["ignored_columns"] = unknown
    return out
