#!/usr/bin/env python3
"""A rough accessibility check on the web app's TSX files. It cannot replace a real audit (axe, a screen reader), but it
catches the common slips: images without alt text, form fields nobody labelled, clickable divs, links that say only
"click here", and pages without a heading. Usage: python3 tools/a11y_scan.py apps/web/src"""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "apps/web/src")
findings: list[str] = []


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


for path in sorted(root.rglob("*.tsx")):
    text = path.read_text()
    rel = path.relative_to(root)
    for m in re.finditer(r"<img\b[^>]*?/?>", text, re.S):
        if not re.search(r"\balt=", m.group(0)):
            findings.append(f"{rel}:{line_of(text, m.start())}: <img> without alt")
    for m in re.finditer(r"<(input|select|textarea)\b([^>]*?)/?>", text, re.S):
        attrs = m.group(2)
        if re.search(r'type="(hidden|submit|checkbox|radio)"', attrs):
            continue
        if not re.search(r"\b(id|aria-label|aria-labelledby)=", attrs):
            before = text[max(0, m.start() - 160):m.start()]
            if "<label" in before and "</label>" not in before.split("<label")[-1]:
                continue  # wrapped inside a label
            findings.append(f"{rel}:{line_of(text, m.start())}: <{m.group(1)}> with no id, aria-label or wrapping label")
    for m in re.finditer(r"<(div|span)\b[^>]*\bonClick=", text):
        findings.append(f"{rel}:{line_of(text, m.start())}: clickable <{m.group(1)}> (use a button or link)")
    for m in re.finditer(r">\s*(click here|here|read more)\s*</(a|Link)>", text, re.I):
        findings.append(f"{rel}:{line_of(text, m.start())}: link text that says nothing on its own")
    if path.name == "page.tsx" and "<h1" not in text and "redirect(" not in text and "notFound(" not in text and "export function" not in text and "ContentView" not in text:
        findings.append(f"{rel}: page without an <h1>")
    for m in re.finditer(r"<button\b[^>]*>\s*</button>", text):
        findings.append(f"{rel}:{line_of(text, m.start())}: empty button")

for f in findings:
    print(f)
print(f"accessibility findings: {len(findings)}")
sys.exit(1 if findings else 0)
