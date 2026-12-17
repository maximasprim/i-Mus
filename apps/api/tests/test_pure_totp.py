import base64
import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("totp", pathlib.Path(__file__).parent.parent / "app" / "iam" / "totp.py")
t = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(t)

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # the key used by RFC 6238's test table


class TotpTests(unittest.TestCase):
    def test_rfc6238_vectors(self):
        for ts, want in ((59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")):
            self.assertEqual(t.totp(RFC_SECRET, ts, digits=8), want, ts)

    def test_six_digit_code_and_window(self):
        now = 1_700_000_000
        code = t.totp(RFC_SECRET, now)
        self.assertEqual(len(code), 6)
        self.assertEqual(t.verify(RFC_SECRET, code, now), t.counter_at(now))
        self.assertIsNotNone(t.verify(RFC_SECRET, code, now + 30))   # one step late
        self.assertIsNotNone(t.verify(RFC_SECRET, code, now - 30))   # one step early
        self.assertIsNone(t.verify(RFC_SECRET, code, now + 120))     # too old
        self.assertIsNone(t.verify(RFC_SECRET, "000000" if code != "000000" else "111111", now))

    def test_a_used_step_cannot_be_reused(self):
        now = 1_700_000_000
        code = t.totp(RFC_SECRET, now)
        step = t.verify(RFC_SECRET, code, now)
        self.assertIsNone(t.verify(RFC_SECRET, code, now, last_counter=step))
        self.assertIsNone(t.verify(RFC_SECRET, code, now + 5, last_counter=step))

    def test_input_is_tolerant_but_strict_about_length(self):
        now = 1_700_000_000
        code = t.totp(RFC_SECRET, now)
        self.assertIsNotNone(t.verify(RFC_SECRET, f"{code[:3]} {code[3:]}", now))
        for bad in ("", "12345", "1234567", "abcdef", None):
            self.assertIsNone(t.verify(RFC_SECRET, bad, now), bad)

    def test_secret_format_and_uri(self):
        s = t.new_secret()
        self.assertEqual(len(s), 32)
        self.assertNotEqual(s, t.new_secret())
        self.assertEqual(len(t.totp(s, 1_700_000_000)), 6)
        uri = t.otpauth_uri(s, "a@example.com", "Commerce SaaS")
        self.assertTrue(uri.startswith("otpauth://totp/Commerce%20SaaS%3Aa%40example.com?"))
        self.assertIn(f"secret={s}", uri)

    def test_recovery_codes(self):
        codes = t.new_recovery_codes()
        self.assertEqual((len(codes), len(set(codes))), (t.RECOVERY_COUNT, t.RECOVERY_COUNT))
        hashes = [t.hash_recovery(c) for c in codes]
        left = t.use_recovery(codes[0].lower().replace("-", " "), hashes)  # case, dash and spacing do not matter
        self.assertEqual(left, hashes[1:])
        self.assertIsNone(t.use_recovery(codes[0], left))  # used up
        self.assertIsNone(t.use_recovery("AAAAA-BBBBB", hashes))
        self.assertIsNone(t.use_recovery("short", hashes))
        self.assertNotIn(codes[0], "".join(hashes))
