import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("ly", pathlib.Path(__file__).parent.parent / "app" / "loyalty" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Settings(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(r.parse(None)["enabled"])
        self.assertFalse(r.parse({"loyalty": "on"})["enabled"])
        self.assertFalse(r.parse({"loyalty": {"enabled": "yes"}})["enabled"])

    def test_values_are_clamped(self):
        s = r.parse({"loyalty": {"enabled": True, "earn_pct": 99, "min_redeem_points": 0, "referrer_monthly_cap": True}})
        self.assertEqual((s["earn_pct"], s["min_redeem_points"], s["referrer_monthly_cap"]), (20, 1, 10))

    def test_problems(self):
        ok = dict(r.DEFAULTS)
        self.assertIsNone(r.problems(ok))
        self.assertIsNotNone(r.problems({**ok, "earn_pct": 0}))
        self.assertIsNotNone(r.problems({**ok, "enabled": 1}))
        self.assertIsNotNone(r.problems({**ok, "earn_pct": True}))
        self.assertIsNotNone(r.problems({**ok, "extra": 1}))
        self.assertIsNotNone(r.problems({k: v for k, v in ok.items() if k != "earn_pct"}))


class Points(unittest.TestCase):
    def test_earning_rounds_down(self):
        self.assertEqual(r.earn_points(100_000, 2), 20)   # KES 1000 at 2% = 20 points
        self.assertEqual(r.earn_points(9_999, 2), 1)
        self.assertEqual(r.earn_points(4_999, 2), 0)
        self.assertEqual(r.earn_points(0, 2), 0)
        self.assertEqual(r.earn_points(-5, 2), 0)

    def test_clawback_is_proportional_and_capped(self):
        self.assertEqual(r.claw_back(20, 100_000, 50_000), 10)
        self.assertEqual(r.claw_back(20, 100_000, 100_000), 20)
        self.assertEqual(r.claw_back(20, 100_000, 900_000), 20)
        self.assertEqual(r.claw_back(0, 100_000, 50_000), 0)
        self.assertEqual(r.claw_back(20, 0, 5), 0)

    def test_redeem_checks(self):
        self.assertIsNone(r.redeem_problem(100, 150, 100))
        for args in ((99, 150, 100), (151, 150, 100), ("100", 150, 100), (True, 150, 100), (2_000_000, 3_000_000, 1)):
            self.assertIsNotNone(r.redeem_problem(*args), args)


class Codes(unittest.TestCase):
    def test_code_shape_and_variety(self):
        c = r.code("LP")
        self.assertTrue(c.startswith("LP") and len(c) == 10 and all(ch in r.CODE_ALPHABET for ch in c[2:]))
        self.assertNotEqual(r.code("LP"), r.code("LP"))

    def test_self_referral(self):
        self.assertIsNotNone(r.referral_problem("a", "a", "x@y.co", "z@y.co", None, None))
        self.assertIsNotNone(r.referral_problem("a", "b", "x@y.co", "X+2@y.co", None, None))
        self.assertIsNotNone(r.referral_problem("a", "b", "x@y.co", "z@y.co", "0712345678", "0712345678"))
        self.assertIsNone(r.referral_problem("a", "b", "x@y.co", "z@y.co", "0712345678", "0722000111"))

    def test_cap(self):
        self.assertTrue(r.under_cap(9, 10))
        self.assertFalse(r.under_cap(10, 10))


if __name__ == "__main__":
    unittest.main()
