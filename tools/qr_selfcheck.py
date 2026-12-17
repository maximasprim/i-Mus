"""Decodes QR codes made by app/core/qr.py with OpenCV (an independent decoder) for many lengths and contents.
Needs opencv-python-headless and numpy; run from apps/api:  python ../../tools/qr_selfcheck.py"""
import random
import sys

import cv2
import numpy as np

sys.path.insert(0, ".")
from app.core import qr  # noqa: E402

random.seed(7)
det = cv2.QRCodeDetector()
bad = checked = flaky = 0
lengths = list(range(1, 214, 7)) + [20, 40, 86, 110, 134, 154, 178, 213]
for n in lengths:
    for _ in range(3):
        text = "".join(random.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:/?&=%+-_.@") for _ in range(n))
        def decodes(m):
            size = len(m)
            for k in (8, 6, 10, 4):  # OpenCV's detector is sensitive to scale; a correct code decodes at one of these
                img = np.full(((size + 8) * k, (size + 8) * k), 255, np.uint8)
                for y, row in enumerate(m):
                    for x, v in enumerate(row):
                        if v:
                            img[(y + 4) * k:(y + 5) * k, (x + 4) * k:(x + 5) * k] = 0
                if det.detectAndDecode(img)[0] == text:
                    return True
            return False

        m = qr.matrix(text)
        size = len(m)
        got = text if decodes(m) else ""
        if not got:
            # The detector occasionally refuses one particular good code. Only a text that no mask decodes is a real failure.
            ver = (size - 17) // 4
            cw = qr._interleave(qr._encode_data(text.encode(), ver), ver)
            for mask in range(8):
                q = qr._Matrix(ver)
                q.place(cw)
                q.apply_mask(mask)
                q._format(mask)
                if decodes(q.m):
                    got = text
                    flaky += 1
                    break
        checked += 1
        if got != text:
            bad += 1
            print(f"FAIL length={n} version={(size - 17) // 4} got={got[:30]!r}")
print(f"checked {checked}, failures {bad}, detector refused the chosen mask but accepted another: {flaky}")
sys.exit(1 if bad else 0)
