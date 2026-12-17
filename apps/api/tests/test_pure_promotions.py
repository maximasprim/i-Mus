import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.promotions import rules as r  # noqa: E402

NOW = datetime(2026, 10, 18, tzinfo=timezone.utc)


def promo(**kw):
    base = {"is_active": True, "starts_at": None, "ends_at": None, "min_subtotal_minor": 0, "max_uses": None, "per_customer_limit": None, "kind": "percent", "value": 1000}
    return {**base, **kw}


def check(p, subtotal=100000, used=0, mine=0):
    return r.refusal(p, subtotal_minor=subtotal, now=NOW, times_used=used, used_by_this_phone=mine)


class Promotions(unittest.TestCase):
    def test_code_normalising(self):
        self.assertEqual(r.normalize_code(" karibu 10 "), "KARIBU10")
        for bad in (None, 5, "", "ab", "has!bang", "x" * 31, "-lead"):
            self.assertIsNone(r.normalize_code(bad), bad)

    def test_value_rules(self):
        self.assertIsNone(r.value_problem("percent", 1000))
        self.assertIsNone(r.value_problem("fixed", 5000))
        for k, v in (("percent", 0), ("percent", 10001), ("fixed", 99), ("fixed", 1.5), ("fixed", True), ("bogus", 5), ("percent", "10")):
            self.assertIsNotNone(r.value_problem(k, v), (k, v))

    def test_discount_maths(self):
        self.assertEqual(r.discount_for("percent", 1000, 150000), 15000)   # 10% of KES 1,500
        self.assertEqual(r.discount_for("percent", 1000, 15050), 1500)     # floored to a whole shilling
        self.assertEqual(r.discount_for("fixed", 20000, 15000), 15000)     # never more than the subtotal
        self.assertEqual(r.discount_for("fixed", 5000, 100000), 5000)
        self.assertEqual(r.discount_for("percent", 10000, 12300), 12300)
        self.assertEqual(r.discount_for("percent", 1, 5000), 0)

    def test_refusals(self):
        self.assertIsNone(check(promo()))
        self.assertIn("not valid", check(promo(is_active=False)))
        self.assertIn("not active yet", check(promo(starts_at=NOW + timedelta(days=1))))
        self.assertIn("expired", check(promo(ends_at=NOW)))
        self.assertIsNone(check(promo(ends_at=NOW + timedelta(seconds=1))))
        self.assertIn("fully used", check(promo(max_uses=5), used=5))
        self.assertIsNone(check(promo(max_uses=5), used=4))
        self.assertIn("already used", check(promo(per_customer_limit=1), mine=1))
        self.assertIn("Spend at least KES 1,000", check(promo(min_subtotal_minor=100000), subtotal=99999))
        self.assertIsNone(check(promo(min_subtotal_minor=100000), subtotal=100000))
        self.assertIn("no discount", check(promo(value=1), subtotal=5000))

    def test_window(self):
        self.assertIsNone(r.window_problem(None, NOW))
        self.assertIsNone(r.window_problem(NOW, NOW + timedelta(days=1)))
        self.assertIsNotNone(r.window_problem(NOW, NOW))


if __name__ == "__main__":
    unittest.main()
