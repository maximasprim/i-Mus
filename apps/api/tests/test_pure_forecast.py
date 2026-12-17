import unittest
from datetime import date, timedelta

from app.analytics import forecast_rules as f

TODAY = date(2026, 10, 19)  # a Monday


def series(days, per_day=5.0, weekly=None):
    first = TODAY - timedelta(days=days)
    return [(first + timedelta(days=i), (weekly[(first + timedelta(days=i)).weekday()] if weekly else per_day)) for i in range(days)]


class Forecast(unittest.TestCase):
    def test_refuses_short_history(self):
        r = f.forecast(series(10), 14, TODAY)
        self.assertFalse(r["ok"])
        self.assertIn("Not enough history", r["reason"])

    def test_refuses_few_sales(self):
        r = f.forecast(series(20, per_day=0.2), 14, TODAY)
        self.assertFalse(r["ok"])
        self.assertIn("Too few sales", r["reason"])

    def test_flat_series_expected_is_level_times_days(self):
        r = f.forecast(series(30), 14, TODAY)
        self.assertTrue(r["ok"])
        self.assertEqual(r["expected"], 70)
        self.assertEqual((r["low"], r["high"]), (70, 70))  # no variation, no range
        self.assertEqual(r["confidence"], "low")  # under 8 weeks

    def test_never_claims_high_confidence_and_range_never_negative(self):
        s = series(70, weekly=[0, 20, 0, 0, 30, 0, 0])
        r = f.forecast(s, 7, TODAY)
        self.assertTrue(r["ok"])
        self.assertGreaterEqual(r["low"], 0)
        self.assertLessEqual(r["low"], r["expected"])
        self.assertGreaterEqual(r["high"], r["expected"])
        self.assertNotEqual(r["confidence"], "high")

    def test_weekly_pattern_used_with_eight_weeks(self):
        weekly = [2, 2, 2, 2, 2, 20, 20]
        r = f.forecast(series(70, weekly=weekly), 7, TODAY)
        self.assertIsNotNone(r["weekday_pattern"])
        self.assertGreater(r["weekday_pattern"]["Sat"], r["weekday_pattern"]["Mon"])
        self.assertEqual(r["expected"], sum(weekly))  # one full week ahead

    def test_no_pattern_with_short_history(self):
        self.assertIsNone(f.forecast(series(30), 7, TODAY)["weekday_pattern"])

    def test_bad_horizon(self):
        self.assertFalse(f.forecast(series(30), 5, TODAY)["ok"])

    def test_dense_fills_gaps(self):
        d = f.dense({date(2026, 10, 2): 4}, date(2026, 10, 1), date(2026, 10, 3))
        self.assertEqual([v for _, v in d], [0, 4, 0])


if __name__ == "__main__":
    unittest.main()
