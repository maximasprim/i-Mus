"""Seller verification documents. Pure functions. The file type is decided from the file's own first bytes, never from its name
or the Content-Type header. Documents are private: only the seller and the shop's staff can read them."""
import re

from app.catalog.images import sniff_image

MAX_BYTES = 3 * 1024 * 1024
MAX_PER_VENDOR = 10
KINDS = {"id_document": "Identity document", "business_registration": "Business registration", "tax_certificate": "Tax certificate", "other": "Other"}
REQUIRED = ("id_document", "business_registration")  # a seller is "verified" when each of these has an accepted document
STATUSES = ("pending", "accepted", "rejected")
_NAME_BAD = re.compile(r"[^A-Za-z0-9._ -]")


def sniff(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    return sniff_image(data)


def upload_problem(data: bytes, kind: str, existing_count: int) -> str | None:
    if kind not in KINDS:
        return "Choose what kind of document this is."
    if not data:
        return "The file is empty."
    if len(data) > MAX_BYTES:
        return f"Documents can be at most {MAX_BYTES // (1024 * 1024)} MB."
    if sniff(data) is None:
        return "Only PDF, PNG, JPEG, WebP or GIF files are accepted."
    if existing_count >= MAX_PER_VENDOR:
        return f"You can keep at most {MAX_PER_VENDOR} documents. Delete one first."
    return None


def clean_filename(name: object, content_type: str) -> str:
    base = _NAME_BAD.sub("", str(name or "").replace("\\", "/").split("/")[-1]).strip(". ")[:80]
    ext = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}.get(content_type, "")
    stem = base.rsplit(".", 1)[0] if "." in base else base
    return (stem or "document") + ext


def can_review(status: str) -> bool:
    return status == "pending"


def can_delete(status: str) -> bool:
    return status in ("pending", "rejected")  # an accepted document is part of the shop's record


def review_problem(decision: object, note: object) -> tuple[dict | None, str | None]:
    if decision not in ("accept", "reject"):
        return None, "Choose accept or reject."
    n = " ".join(re.sub(r"<[^>]*>", " ", str(note or "")).split())[:300]
    if decision == "reject" and len(n) < 3:
        return None, "Say why the document is rejected so the seller can fix it."
    return {"status": "accepted" if decision == "accept" else "rejected", "note": n}, None


def verification(docs: list[dict]) -> dict:
    """docs: [{kind, status}]. Reports which required kinds are accepted, and whether the seller is verified."""
    accepted = {d["kind"] for d in docs if d["status"] == "accepted"}
    missing = [k for k in REQUIRED if k not in accepted]
    return {"verified": not missing, "missing": missing, "missing_labels": [KINDS[k] for k in missing]}


def retention_due(*, days: int, doc_status: str, vendor_status: str, reviewed_at, created_at, now) -> bool:
    """Whether a document should be deleted under the retention setting (days <= 0 means keep everything).
    Only documents of no further use are removed: rejected documents, and every document of a rejected seller, `days`
    after the review (or upload, if never reviewed). Accepted documents of sellers still trading are kept; how long
    to keep those is a legal decision this code does not make."""
    from datetime import timedelta, timezone

    if days <= 0 or not (doc_status == "rejected" or vendor_status == "rejected"):
        return False
    ref = reviewed_at or created_at
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)  # SQLite hands back naive datetimes
    return now - ref >= timedelta(days=days)
