"""Minimal PDF writer (standard library only): A4 pages, Helvetica and Helvetica-Bold, text, rules, simple tables.
Enough for statements and receipts. Text outside Latin-1 is replaced with "?". Checked here with pdftotext and qpdf."""
import zlib

# Glyph widths (1/1000 em) for ASCII 32..126, from the standard Helvetica font metrics.
_W = {"F1": [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584],
      "F2": [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]}

PAGE_W, PAGE_H = 595.28, 841.89
MARGIN = 48.0


def width(text: str, size: float, bold: bool = False) -> float:
    t = _W["F2" if bold else "F1"]
    return sum(t[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in text) * size / 1000


def clean(text: object) -> str:
    s = "".join(c if (32 <= ord(c) <= 126 or 161 <= ord(c) <= 255) else ("?" if ord(c) > 126 else " ") for c in str(text))
    return s


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def fit(text: str, max_width: float, size: float, bold: bool = False) -> str:
    """Shortens text with an ellipsis so it fits the width."""
    text = clean(text)
    if width(text, size, bold) <= max_width:
        return text
    while text and width(text + "...", size, bold) > max_width:
        text = text[:-1]
    return text + "..."


class Pdf:
    def __init__(self, title: str = "", footer: str = "") -> None:
        self.title, self.footer = clean(title), clean(footer)
        self.pages: list[list[str]] = []
        self.y = 0.0
        self._new_page()

    def _new_page(self) -> None:
        self.pages.append([])
        self.y = PAGE_H - MARGIN

    @property
    def _ops(self) -> list[str]:
        return self.pages[-1]

    def ensure(self, height: float) -> None:
        if self.y - height < MARGIN + 18:
            self._new_page()

    def text(self, x: float, text: str, size: float = 10, bold: bool = False, align: str = "left", advance: float = 0) -> None:
        text = clean(text)
        w = width(text, size, bold)
        if align == "right":
            x -= w
        elif align == "center":
            x -= w / 2
        self._ops.append(f"BT /{'F2' if bold else 'F1'} {size:.1f} Tf {x:.2f} {self.y:.2f} Td ({_esc(text)}) Tj ET")
        self.y -= advance

    def line(self, x1: float = MARGIN, x2: float = PAGE_W - MARGIN, gap: float = 6) -> None:
        self.y -= gap / 2
        self._ops.append(f"0.6 w {x1:.2f} {self.y:.2f} m {x2:.2f} {self.y:.2f} l S")
        self.y -= gap / 2

    def space(self, h: float) -> None:
        self.y -= h

    def paragraph(self, text: str, size: float = 10, bold: bool = False, leading: float = 0, max_width: float | None = None) -> None:
        max_width = max_width or (PAGE_W - 2 * MARGIN)
        leading = leading or size * 1.35
        for raw in clean(text).split("\n"):
            words, line = raw.split(" "), ""
            for w in words:
                trial = (line + " " + w).strip()
                if width(trial, size, bold) <= max_width or not line:
                    line = trial
                else:
                    self.ensure(leading)
                    self.text(MARGIN, line, size, bold, advance=leading)
                    line = w
            self.ensure(leading)
            self.text(MARGIN, line, size, bold, advance=leading)

    def table(self, columns: list[tuple[str, float, str]], rows: list[list[str]], size: float = 9, bold_last: bool = False) -> None:
        """columns: (heading, width in points, "left" or "right"). The header repeats on each page."""
        total = sum(c[1] for c in columns)
        scale = (PAGE_W - 2 * MARGIN) / total if total > PAGE_W - 2 * MARGIN else 1.0
        cols = [(h, w * scale, a) for h, w, a in columns]

        def draw(cells: list[str], bold: bool) -> None:
            x = MARGIN
            for (h, w, a), cell in zip(cols, cells):
                cell = fit(cell, w - 6, size, bold)
                self.text(x + (w - 3 if a == "right" else 3), cell, size, bold, align="right" if a == "right" else "left")
                x += w
            self.y -= size * 1.6

        def header() -> None:
            top = self.y
            draw([c[0] for c in cols], True)
            self.y = top - 4  # the rule sits just under the heading text, not through the first row
            self.line(gap=0)
            self.y = top - size * 1.6 - 3

        self.ensure(size * 5)
        header()
        for i, r in enumerate(rows):
            if self.y - size * 1.6 < MARGIN + 18:
                self._new_page()
                header()
            draw(r, bold_last and i == len(rows) - 1)

    def render(self) -> bytes:
        objs: list[bytes] = []

        def add(data: bytes) -> int:
            objs.append(data)
            return len(objs)

        add(b"")  # 1: catalog (filled below)
        add(b"")  # 2: pages
        add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")  # 3
        add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")  # 4
        kids = []
        n = len(self.pages)
        for i, ops in enumerate(self.pages, 1):
            foot = [f"BT /F1 8 Tf {MARGIN:.2f} {MARGIN - 10:.2f} Td ({_esc(self.footer)}) Tj ET" if self.footer else "",
                    f"BT /F1 8 Tf {PAGE_W - MARGIN - width(f'Page {i} of {n}', 8):.2f} {MARGIN - 10:.2f} Td (Page {i} of {n}) Tj ET"]
            stream = zlib.compress("\n".join(ops + foot).encode("latin-1", "replace"))
            c = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
            p = add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {c} 0 R >>".encode())
            kids.append(f"{p} 0 R")
        objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {n} >>".encode()
        objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        info = add(f"<< /Title ({_esc(self.title)}) /Producer (Commerce SaaS) >>".encode())
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, o in enumerate(objs, 1):
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)
