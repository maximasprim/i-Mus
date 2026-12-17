import unittest
from datetime import datetime, timedelta, timezone

from app.iam import phone_rules as p

NOW = datetime(2026, 10, 25, 9, 0, tzinfo=timezone.utc)
UID = "u1"


class TestPhoneRules(unittest.TestCase):
    def test_normalize(self):
        for raw in ("0712345678", "+254712345678", "254 712-345-678", "0112345678"):
            self.assertTrue(p.normalize(raw).startswith("254"), raw)
        self.assertEqual(p.normalize("0712 345 678"), "254712345678")
        for bad in ("", None, "12345", "0212345678", "+255712345678", "07123456789"):
            self.assertIsNone(p.normalize(bad), bad)

    def test_mask_hides_the_middle(self):
        self.assertEqual(p.mask("254712345678"), "25471****678")
        self.assertIsNone(p.mask(None))

    def test_codes_are_six_digits(self):
        for _ in range(200):
            c = p.new_code()
            self.assertEqual(len(c), 6)
            self.assertTrue(c.isdigit())

    def test_hash_is_bound_to_user_and_number(self):
        h = p.hash_code(UID, "254712345678", "123456")
        self.assertNotEqual(h, p.hash_code("u2", "254712345678", "123456"))
        self.assertNotEqual(h, p.hash_code(UID, "254712345679", "123456"))

    def test_resend_wait(self):
        self.assertEqual(p.can_send(now=NOW, last_sent_at=None), 0)
        self.assertEqual(p.can_send(now=NOW, last_sent_at=NOW - timedelta(seconds=10)), 50)
        self.assertEqual(p.can_send(now=NOW, last_sent_at=NOW - timedelta(seconds=61)), 0)
        self.assertEqual(p.can_send(now=NOW, last_sent_at=(NOW - timedelta(seconds=10)).replace(tzinfo=None)), 50)

    def check(self, code="123456", **kw):
        base = dict(now=NOW, expires_at=NOW + timedelta(minutes=5), attempts=0, stored_hash=p.hash_code(UID, "254712345678", "123456"), user_id=UID, phone="254712345678", code=code)
        base.update(kw)
        return p.check(**base)

    def test_check_outcomes(self):
        self.assertEqual(self.check(), "ok")
        self.assertEqual(self.check(code=" 123456 "), "ok")
        self.assertEqual(self.check(code="000000"), "wrong")
        self.assertEqual(self.check(expires_at=NOW), "expired")
        self.assertEqual(self.check(attempts=5), "locked")
        self.assertEqual(self.check(attempts=5, code="123456"), "locked")
        self.assertEqual(self.check(stored_hash=None), "none")
        self.assertEqual(self.check(phone=None), "none")
        self.assertEqual(self.check(phone="254799999999"), "wrong")


if __name__ == "__main__":
    unittest.main()
