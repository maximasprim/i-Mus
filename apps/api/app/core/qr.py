"""QR code encoder (standard library only). Byte mode, error correction level M, versions 1 to 10 (up to 213 bytes).
Used to show the authenticator-app setup code as an SVG picture. Follows ISO/IEC 18004; checked by decoding the output
with an independent decoder (tests/test_pure_qr.py has the structural checks, tools/qr_selfcheck.py the decoding one)."""

_ECC_PER_BLOCK = [None, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26]  # level M, index = version
_BLOCKS = [None, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5]
MAX_VERSION = 10


def _raw_modules(ver: int) -> int:
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        a = ver // 7 + 2
        n -= (25 * a - 10) * a - 55
        if ver >= 7:
            n -= 36
    return n


def _data_codewords(ver: int) -> int:
    return _raw_modules(ver) // 8 - _ECC_PER_BLOCK[ver] * _BLOCKS[ver]


def _gf_tables():
    exp, log = [0] * 512, [0] * 256
    x = 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_EXP, _LOG = _gf_tables()


def _mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _generator(degree: int) -> list[int]:
    g = [1]
    for i in range(degree):
        nxt = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            nxt[j] ^= c
            nxt[j + 1] ^= _mul(c, _EXP[i])
        g = nxt
    return g  # highest power first, leading coefficient 1


def _remainder(data: list[int], degree: int) -> list[int]:
    gen = _generator(degree)
    rem = list(data) + [0] * degree
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, len(gen)):
                rem[i + j] ^= _mul(gen[j], c)
    return rem[len(data):]


def _bits(value: int, n: int) -> list[int]:
    return [(value >> i) & 1 for i in range(n - 1, -1, -1)]


def _encode_data(payload: bytes, ver: int) -> list[int]:
    bits = _bits(0b0100, 4) + _bits(len(payload), 8 if ver <= 9 else 16)
    for b in payload:
        bits += _bits(b, 8)
    cap = _data_codewords(ver) * 8
    bits += [0] * min(4, cap - len(bits))
    bits += [0] * (-len(bits) % 8)
    out = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(out) < cap // 8:
        out.append(pad)
        pad ^= 0xEC ^ 0x11
    return out


def _interleave(data: list[int], ver: int) -> list[int]:
    nb, ecc = _BLOCKS[ver], _ECC_PER_BLOCK[ver]
    raw = _raw_modules(ver) // 8
    short_blocks = nb - raw % nb
    short_len = raw // nb
    blocks, k = [], 0
    for i in range(nb):
        n = short_len - ecc + (0 if i < short_blocks else 1)
        d = data[k:k + n]
        k += n
        blocks.append((d, _remainder(d, ecc)))
    out = []
    for i in range(max(len(d) for d, _ in blocks)):
        for d, _ in blocks:
            if i < len(d):
                out.append(d[i])
    for i in range(ecc):
        for _, e in blocks:
            out.append(e[i])
    return out


class _Matrix:
    def __init__(self, ver: int) -> None:
        self.ver, self.size = ver, ver * 4 + 17
        self.m = [[False] * self.size for _ in range(self.size)]
        self.fn = [[False] * self.size for _ in range(self.size)]
        self._function_patterns()

    def _set(self, x: int, y: int, dark: bool) -> None:
        self.m[y][x] = dark
        self.fn[y][x] = True

    def _function_patterns(self) -> None:
        s = self.size
        for i in range(s):
            self._set(6, i, i % 2 == 0)
            self._set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (s - 4, 3), (3, s - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < s and 0 <= y < s:
                        self._set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = self._alignment_positions()
        for i, cx in enumerate(pos):
            for j, cy in enumerate(pos):
                if (i == 0 and j == 0) or (i == 0 and j == len(pos) - 1) or (i == len(pos) - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
        self._format(0)  # reserve the areas; real bits are drawn after the mask is chosen
        self._version_bits()

    def _alignment_positions(self) -> list[int]:
        if self.ver == 1:
            return []
        n = self.ver // 7 + 2
        step = (self.ver * 4 + n * 2 + 1) // (n * 2 - 2) * 2
        return list(reversed([self.size - 7 - i * step for i in range(n - 1)] + [6]))

    def _version_bits(self) -> None:
        if self.ver < 7:
            return
        rem = self.ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (self.ver << 12) | rem
        for i in range(18):
            b = (bits >> i) & 1 == 1
            a, c = self.size - 11 + i % 3, i // 3
            self._set(a, c, b)
            self._set(c, a, b)

    def _format(self, mask: int) -> None:
        data = (0 << 3) | mask  # error correction level M has format value 0
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        g = lambda i: (bits >> i) & 1 == 1  # noqa: E731
        s = self.size
        for i in range(6):
            self._set(8, i, g(i))
        self._set(8, 7, g(6))
        self._set(8, 8, g(7))
        self._set(7, 8, g(8))
        for i in range(9, 15):
            self._set(14 - i, 8, g(i))
        for i in range(8):
            self._set(s - 1 - i, 8, g(i))
        for i in range(8, 15):
            self._set(8, s - 15 + i, g(i))
        self._set(8, s - 8, True)

    def place(self, codewords: list[int]) -> None:
        bits = [(c >> (7 - i)) & 1 for c in codewords for i in range(8)]
        k, s = 0, self.size
        x = s - 1
        up = True
        while x > 0:
            if x == 6:
                x -= 1
            for step in range(s):
                y = s - 1 - step if up else step
                for dx in (0, 1):
                    xx = x - dx
                    if not self.fn[y][xx]:
                        self.m[y][xx] = k < len(bits) and bits[k] == 1
                        k += 1
            up = not up
            x -= 2

    def apply_mask(self, mask: int) -> None:
        f = _MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fn[y][x] and f(x, y):
                    self.m[y][x] = not self.m[y][x]

    def penalty(self) -> int:
        s, m, score = self.size, self.m, 0
        for lines in (m, [list(col) for col in zip(*m)]):
            for row in lines:
                run, prev = 1, row[0]
                for v in row[1:]:
                    if v == prev:
                        run += 1
                    else:
                        score += run - 2 if run >= 5 else 0
                        run, prev = 1, v
                score += run - 2 if run >= 5 else 0
                text = "".join("1" if v else "0" for v in row)
                score += 40 * (text.count("10111010000") + text.count("00001011101"))
        for y in range(s - 1):
            for x in range(s - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    score += 3
        dark = sum(v for row in m for v in row)
        score += 10 * (abs(dark * 20 - s * s * 10) // (s * s) if s else 0)
        return score


_MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


def matrix(text: str) -> list[list[bool]]:
    payload = text.encode("utf-8")
    ver = next((v for v in range(1, MAX_VERSION + 1) if len(payload) <= _data_codewords(v) - (2 if v <= 9 else 3)), None)
    if ver is None:
        raise ValueError("text is too long for this QR encoder")
    codewords = _interleave(_encode_data(payload, ver), ver)
    best = None
    for mask in range(8):
        q = _Matrix(ver)
        q.place(codewords)
        q.apply_mask(mask)
        q._format(mask)
        p = q.penalty()
        if best is None or p < best[0]:
            best = (p, q.m)
    return best[1]


def svg(text: str, *, scale: int = 6, border: int = 4) -> str:
    m = matrix(text)
    n = len(m) + 2 * border
    cells = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="{n * scale}" height="{n * scale}" shape-rendering="crispEdges" role="img" aria-label="QR code">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{cells}" fill="#000"/></svg>')
