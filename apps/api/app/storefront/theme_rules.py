"""Pure storefront theme rules. A theme is a small set of safe choices (preset, accent colour, texts, grid
width). There is deliberately no custom HTML, CSS or script: a shop cannot break or hijack its own checkout."""

import re

PRESETS = ("classic", "modern", "earthy")
GRID_COLUMNS = (2, 3, 4)
MIN_CONTRAST = 4.5  # WCAG AA for the white text drawn on the accent colour
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_WS = re.compile(r"\s+")

DEFAULTS = {
    "preset": "classic", "accent": "#14532d", "title": "", "tagline": "", "announcement": "", "footer": "", "grid_columns": 3,
}
LIMITS = {"title": 60, "tagline": 140, "announcement": 200, "footer": 300}


def _channel(v: int) -> float:
    c = v / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_with_white(hex_color: str) -> float:
    return 1.05 / (luminance(hex_color) + 0.05)


def clean_text(value: object, limit: int) -> str | None:
    """Single-line text, whitespace collapsed; None when not text or too long."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    t = _WS.sub(" ", value).strip()
    return t if len(t) <= limit else None


def validate(theme: object) -> tuple[dict | None, list[str]]:
    """Returns (clean theme with defaults filled, problems). Unknown keys are refused, not ignored."""
    if not isinstance(theme, dict):
        return None, ["Theme must be an object."]
    problems: list[str] = []
    unknown = sorted(set(theme) - set(DEFAULTS))
    if unknown:
        problems.append("Unknown settings: " + ", ".join(unknown))
    out = dict(DEFAULTS)
    if "preset" in theme:
        if theme["preset"] not in PRESETS:
            problems.append("Choose one of the available looks: " + ", ".join(PRESETS))
        else:
            out["preset"] = theme["preset"]
    if "accent" in theme:
        a = theme["accent"]
        if not isinstance(a, str) or not _HEX.match(a):
            problems.append("Accent colour must look like #14532d.")
        elif contrast_with_white(a) < MIN_CONTRAST:
            problems.append("That accent colour is too light: white button text would be hard to read. Pick a darker colour.")
        else:
            out["accent"] = a.lower()
    if "grid_columns" in theme:
        g = theme["grid_columns"]
        if isinstance(g, bool) or g not in GRID_COLUMNS:
            problems.append("Products per row must be 2, 3 or 4.")
        else:
            out["grid_columns"] = g
    for key, limit in LIMITS.items():
        if key in theme:
            t = clean_text(theme[key], limit)
            if t is None:
                problems.append(f"{key.capitalize()} must be text of at most {limit} characters.")
            else:
                out[key] = t
    return (None, problems) if problems else (out, [])


def resolve(stored: object) -> dict:
    """Theme for display: stored values over defaults; anything invalid falls back to the default."""
    clean, _ = validate(stored if isinstance(stored, dict) else {})
    if clean is not None:
        return clean
    out = dict(DEFAULTS)
    if isinstance(stored, dict):  # keep whichever keys are individually valid
        for k in DEFAULTS:
            if k in stored:
                one, probs = validate({k: stored[k]})
                if not probs and one is not None:
                    out[k] = one[k]
    return out
