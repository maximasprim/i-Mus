import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.analytics import rules as r  # noqa: E402

TODAY = date(2026, 10, 18)


class Analytics(unittest.TestCase):
    def test_default_range_is_last_30_days(self):
        s, e, p = r.parse_range(None, None, TODAY)
        self.assertEqual((s, e, p), (date(2026, 9, 19), TODAY, None))
        self.assertEqual((e - s).days + 1, 30)

    def test_range_problems(self):
        self.assertIsNotNone(r.parse_range("nope", None, TODAY)[2])
        self.assertIsNotNone(r.parse_range("2026-10-10", "2026-10-01", TODAY)[2])
        self.assertIsNotNone(r.parse_range("2025-01-01", "2026-10-18", TODAY)[2])
        self.assertIsNotNone(r.parse_range("2026-11-01", "2026-11-05", TODAY)[2])
        self.assertIsNone(r.parse_range("2026-10-01", "2027-01-01", TODAY)[2])  # a future end is clipped to today

    def test_utc_bounds_follow_kenya_midnight(self):
        lo, hi = r.utc_bounds(date(2026, 10, 18), date(2026, 10, 18))
        self.assertEqual(lo, datetime(2026, 10, 17, 21, 0, tzinfo=timezone.utc))
        self.assertEqual(hi, datetime(2026, 10, 18, 21, 0, tzinfo=timezone.utc))

    def test_previous_range(self):
        self.assertEqual(r.previous_range(date(2026, 10, 11), date(2026, 10, 17)), (date(2026, 10, 4), date(2026, 10, 10)))

    def test_day_buckets_use_kenya_time(self):
        late = datetime(2026, 10, 17, 22, 30, tzinfo=timezone.utc)  # 01:30 on the 18th in Nairobi
        self.assertEqual(r.day_of(late), date(2026, 10, 18))
        self.assertEqual(r.day_of(late.replace(tzinfo=None)), date(2026, 10, 18))

    def test_daily_series_fills_gaps_and_nets_refunds(self):
        t = lambda d, h: datetime(2026, 10, d, h, tzinfo=timezone.utc)  # noqa: E731
        series = r.daily_series(date(2026, 10, 16), date(2026, 10, 18), [(t(16, 9), 10000), (t(18, 9), 5000), (t(18, 10), -2000)])
        self.assertEqual([x["date"] for x in series], ["2026-10-16", "2026-10-17", "2026-10-18"])
        self.assertEqual(series[1]["net_minor"], 0)
        self.assertEqual((series[2]["sales"], series[2]["sales_minor"], series[2]["refunds_minor"], series[2]["net_minor"]), (1, 5000, 2000, 3000))
        tot = r.totals(series)
        self.assertEqual((tot["sales"], tot["net_minor"], tot["average_sale_minor"]), (2, 13000, 7500))

    def test_entries_outside_range_are_ignored(self):
        series = r.daily_series(date(2026, 10, 18), date(2026, 10, 18), [(datetime(2026, 9, 1, tzinfo=timezone.utc), 999)])
        self.assertEqual(r.totals(series)["net_minor"], 0)

    def test_totals_empty(self):
        self.assertEqual(r.totals([])["average_sale_minor"], 0)

    def test_growth(self):
        self.assertEqual(r.growth_pct(150, 100), 50.0)
        self.assertEqual(r.growth_pct(50, 100), -50.0)
        self.assertIsNone(r.growth_pct(100, 0))

    def test_csv_safety(self):
        self.assertEqual(r.csv_safe("=1+1"), "'=1+1")
        self.assertEqual(r.csv_safe("+cmd"), "'+cmd")
        self.assertEqual(r.csv_safe('say "hi", ok'), '"say ""hi"", ok"')
        self.assertEqual(r.csv_safe(1500), "1500")
        self.assertEqual(r.csv_safe(-2000), "-2000")
        self.assertEqual(r.csv_safe("-2000"), "'-2000")  # the same text typed as a string is treated as untrusted
        out = r.csv_rows(["a", "b"], [["=x", 2]])
        self.assertEqual(out, "a,b\r\n'=x,2\r\n")


if __name__ == "__main__":
    unittest.main()
