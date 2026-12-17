"""Pure image rules (no framework): what we accept as a product photo.

The type is decided from the file's own first bytes, never from the filename or the Content-Type header,
because both are chosen by the uploader."""

MAX_BYTES = 3 * 1024 * 1024
MAX_PER_PRODUCT = 8


def sniff_image(data: bytes) -> str | None:
    """Returns the content type for PNG, JPEG, WebP or GIF data, otherwise None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def upload_problem(data: bytes, existing_count: int) -> str | None:
    if not data:
        return "The file is empty."
    if len(data) > MAX_BYTES:
        return f"Photos can be at most {MAX_BYTES // (1024 * 1024)} MB."
    if sniff_image(data) is None:
        return "Only PNG, JPEG, WebP or GIF photos are accepted."
    if existing_count >= MAX_PER_PRODUCT:
        return f"A product can have at most {MAX_PER_PRODUCT} photos."
    return None


def clean_alt(text: str | None) -> str:
    return " ".join((text or "").split())[:200]
