import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.customers import rules as r  # noqa: E402

NOW = datetime(2026, 10, 17, tzinfo=timezone.utc)


def o(status, total, days_ago):
    return {"status": status, "total_minor": total, "created_at": NOW - timedelta(days=days_ago)}


class Customers(unittest.TestCase):
    def test_only_kept_money_counts(self):
        s = r.summarize([o("delivered", 1000, 10), o("paid", 500, 2), o("cancelled", 9999, 1), o("pending_payment", 700, 1), o("refunded", 800, 3)])
        self.assertEqual((s["orders"], s["spent_minor"]), (2, 1500))
        self.assertEqual(s["last_order_at"], NOW - timedelta(days=2))
        self.assertEqual(s["first_order_at"], NOW - timedelta(days=10))

    def test_empty(self):
        s = r.summarize([])
        self.assertEqual((s["orders"], s["spent_minor"], s["last_order_at"]), (0, 0, None))

    def test_segments(self):
        self.assertEqual(r.segment(0, None, NOW), "prospect")
        self.assertEqual(r.segment(1, NOW - timedelta(days=5), NOW), "new")
        self.assertEqual(r.segment(3, NOW - timedelta(days=5), NOW), "repeat")
        self.assertEqual(r.segment(3, NOW - timedelta(days=91), NOW), "lapsed")
        self.assertEqual(r.segment(1, NOW - timedelta(days=90), NOW), "new")  # exactly 90 days is not lapsed

    def test_tags(self):
        self.assertEqual(r.clean_tags([" VIP ", "vip", "Wholesale", ""]), (["vip", "wholesale"], None))
        for bad in ("vip", [1], ["x" * 31], [str(i) for i in range(11)]):
            self.assertIsNotNone(r.clean_tags(bad)[1], bad)

    def test_note(self):
        self.assertEqual(r.clean_note("  hi "), ("hi", None))
        self.assertEqual(r.clean_note(None), ("", None))
        self.assertIsNotNone(r.clean_note("x" * 2001)[1])
        self.assertIsNotNone(r.clean_note(5)[1])

    def test_fill_rules(self):
        self.assertTrue(r.should_fill_name("", "Wanjiru"))
        self.assertTrue(r.should_fill_name(None, "Wanjiru"))
        self.assertFalse(r.should_fill_name("Wanjiru K", "Wanjiru"))
        self.assertFalse(r.should_fill_name("", "  "))
        self.assertTrue(r.should_fill_email(None, "a@b.co"))
        self.assertFalse(r.should_fill_email("x@y.co", "a@b.co"))


if __name__ == "__main__":
    unittest.main()
