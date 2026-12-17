"""Pure rules for image assistance: read an image's size from its own bytes, basic quality checks, strip hidden metadata
before anything leaves the server, and validate the model's suggestions against the shop's own categories and attributes.
Quality checks here are deliberately simple (size and shape); blur or lighting would need real image decoding. No database here."""

import hashlib
import struct

from app.ai.rules import clean_generated

MIN_SIDE_OK, MIN_SIDE_WARN = 600, 300
MAX_ASPECT = 3.0
MIN_FILE_BYTES = 8 * 1024
AI_TYPES = ("image/jpeg", "image/png")  # the two formats whose hidden metadata we can strip exactly


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dimensions(data: bytes) -> tuple[int, int] | None:
    """(width, height) from the file's own header, or None when it cannot be read."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return _webp(data)
        if data[:3] == b"\xff\xd8\xff":
            return _jpeg(data)
    except (struct.error, IndexError):
        return None
    return None


def _jpeg(data: bytes) -> tuple[int, int] | None:
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        if marker == 0xDA:
            return None
        i += 2 + length
    return None


def _webp(data: bytes) -> tuple[int, int] | None:
    kind = data[12:16]
    if kind == b"VP8X":
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    if kind == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", data[26:30])
        return w & 0x3FFF, h & 0x3FFF
    return None


def quality_issues(size: tuple[int, int] | None, byte_count: int) -> list[dict]:
    """Basic checks only. Each issue: {code, severity, message}."""
    out = []
    if size is None:
        return [{"code": "unreadable", "severity": "warning", "message": "The picture's size could not be read."}]
    w, h = size
    short, long_ = min(w, h), max(w, h)
    if short < MIN_SIDE_WARN:
        out.append({"code": "very_low_resolution", "severity": "warning", "message": f"The photo is only {w}×{h} pixels and will look blurry. Aim for at least {MIN_SIDE_OK} pixels on the short side."})
    elif short < MIN_SIDE_OK:
        out.append({"code": "low_resolution", "severity": "info", "message": f"The photo is {w}×{h} pixels. It may look soft on large screens; {MIN_SIDE_OK} pixels or more on the short side is better."})
    if short > 0 and long_ / short > MAX_ASPECT:
        out.append({"code": "extreme_shape", "severity": "warning", "message": "The photo is very long and thin and will be cropped awkwardly. A square or 4:3 photo works best."})
    if byte_count < MIN_FILE_BYTES:
        out.append({"code": "tiny_file", "severity": "info", "message": "The file is very small, which usually means heavy compression or a thumbnail."})
    return out


def strip_metadata(data: bytes, content_type: str) -> bytes | None:
    """Removes EXIF/XMP/comment data (which can hold GPS position and device details). None for formats we cannot
    strip exactly, so they are never sent to an AI provider."""
    if content_type == "image/jpeg" and data[:2] == b"\xff\xd8":
        return _strip_jpeg(data)
    if content_type == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n":
        return _strip_png(data)
    return None


def _strip_jpeg(data: bytes) -> bytes | None:
    out, i = bytearray(data[:2]), 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker == 0xDA:  # start of scan: the rest is picture data
            out += data[i:]
            return bytes(out)
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        end = i + 2 + length
        if end > len(data):
            return None
        drop = marker == 0xFE or marker == 0xE1 or 0xE3 <= marker <= 0xEF
        if not drop:
            out += data[i:end]
        i = end
    return None


def _strip_png(data: bytes) -> bytes | None:
    out, i = bytearray(data[:8]), 8
    while i + 12 <= len(data):
        length = struct.unpack(">I", data[i:i + 4])[0]
        end = i + 12 + length
        if end > len(data):
            return None
        if data[i + 4:i + 8] not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"):
            out += data[i:end]
        i = end
    return bytes(out) if i == len(data) else None


def validate_suggestion(obj: object, vocabulary: dict[str, list[str]]) -> tuple[dict | None, str | None]:
    """vocabulary: the shop's category name -> its attribute names. A suggested category must be one of them and
    attributes must be ones that category defines; anything else is dropped, never invented into the catalogue."""
    if not isinstance(obj, dict):
        return None, "Not an object."
    by_lower = {name.lower(): name for name in vocabulary}
    raw_cat = clean_generated(obj.get("category"), 80)
    category = by_lower.get(raw_cat.lower()) if raw_cat else None
    allowed = {a.lower(): a for a in vocabulary.get(category, [])} if category else {}
    attrs: dict[str, str] = {}
    raw_attrs = obj.get("attributes")
    for k, v in (raw_attrs.items() if isinstance(raw_attrs, dict) else []):
        key = allowed.get(str(k).strip().lower())
        val = clean_generated(v if isinstance(v, str) else (str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None), 60)
        if key and val and len(attrs) < 12:
            attrs[key] = val
    description = clean_generated(obj.get("description"), 1500, multiline=True)
    alt = clean_generated(obj.get("alt_text"), 200)
    if not (category or attrs or description or alt):
        return None, "Nothing usable in the reply."
    return {"category": category, "attributes": attrs, "description": description, "alt_text": alt}, None
