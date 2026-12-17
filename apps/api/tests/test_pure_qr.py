import unittest

from app.core import qr


class TestQr(unittest.TestCase):
    def test_size_follows_version(self):
        self.assertEqual(len(qr.matrix("hi")), 21)  # version 1
        self.assertEqual(len(qr.matrix("x" * 30)), 29)  # version 3
        self.assertEqual(len(qr.matrix("x" * 200)), 57)  # version 10

    def test_finder_patterns_and_timing(self):
        m = qr.matrix("otpauth://totp/Shop:me@example.com?secret=JBSWY3DPEHPK3PXP&issuer=Shop")
        n = len(m)
        for ox, oy in ((0, 0), (n - 7, 0), (0, n - 7)):
            self.assertTrue(all(m[oy][ox + i] and m[oy + 6][ox + i] and m[oy + i][ox] and m[oy + i][ox + 6] for i in range(7)))
            self.assertTrue(m[oy + 3][ox + 3] and not m[oy + 1][ox + 1])
        self.assertTrue(all(m[6][i] == (i % 2 == 0) for i in range(8, n - 8)))
        self.assertTrue(m[n - 8][8])  # the fixed dark module

    def test_same_input_same_picture(self):
        self.assertEqual(qr.matrix("abc"), qr.matrix("abc"))
        self.assertNotEqual(qr.matrix("abc"), qr.matrix("abd"))

    def test_too_long_is_refused(self):
        with self.assertRaises(ValueError):
            qr.matrix("x" * 400)

    def test_svg_is_a_picture_with_no_script(self):
        s = qr.svg("hello")
        self.assertTrue(s.startswith("<svg") and s.endswith("</svg>"))
        self.assertNotIn("<script", s)

    def test_reed_solomon_known_vector(self):
        # ISO 18004 worked example: "01234567" version 1-M style data; here check a stable property instead:
        # appending the remainder makes the codeword divisible by the generator (all syndromes zero).
        data = list(range(1, 17))
        ecc = qr._remainder(data, 10)
        word = data + ecc
        for i in range(10):
            acc = 0
            for c in word:
                acc = qr._mul(acc, qr._EXP[i]) ^ c
            self.assertEqual(acc, 0)


if __name__ == "__main__":
    unittest.main()
