"""Standard-library tests for billing/lifecycle.py."""
import importlib.util
import pathlib
import unittest
from datetime import datetime, timedelta, timezone

_spec = importlib.util.spec_from_file_location("lifecycle", pathlib.Path(__file__).parent.parent / "app" / "billing" / "lifecycle.py")
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
D = timedelta


class Evaluate(unittest.TestCase):
    def test_trial_running(self):
        self.assertEqual(lc.evaluate("trialing", 250000, NOW + D(days=3), None, NOW), "trialing")

    def test_trial_over_goes_to_grace(self):
        self.assertEqual(lc.evaluate("trialing", 250000, NOW - D(hours=1), None, NOW), "past_due")

    def test_grace_runs_out(self):
        self.assertEqual(lc.evaluate("past_due", 250000, None, NOW - D(days=6, hours=23), NOW), "past_due")
        self.assertEqual(lc.evaluate("past_due", 250000, None, NOW - D(days=7), NOW), "cancelled")

    def test_paid_up_stays_active(self):
        self.assertEqual(lc.evaluate("active", 250000, None, NOW + D(days=1), NOW), "active")

    def test_lapsed_active_goes_past_due(self):
        self.assertEqual(lc.evaluate("active", 250000, None, NOW - D(seconds=1), NOW), "past_due")

    def test_a_lapsed_trial_is_still_cancelled_after_grace(self):
        trial_end = NOW - D(days=8)
        self.assertEqual(lc.evaluate("past_due", 250000, trial_end, None, NOW), "cancelled")
        self.assertEqual(lc.evaluate("past_due", 250000, NOW - D(days=2), None, NOW), "past_due")

    def test_free_plan_never_lapses(self):
        self.assertEqual(lc.evaluate("active", 0, None, NOW - D(days=400), NOW), "active")

    def test_cancelled_stays_cancelled(self):
        self.assertEqual(lc.evaluate("cancelled", 250000, None, NOW + D(days=30), NOW), "cancelled")

    def test_no_date_on_record_is_left_alone(self):
        self.assertEqual(lc.evaluate("active", 250000, None, None, NOW), "active")

    def test_naive_database_dates(self):
        past = (NOW - D(days=1)).replace(tzinfo=None)
        self.assertEqual(lc.evaluate("active", 250000, None, past, NOW), "past_due")

    def test_due_date_by_status(self):
        t, p = NOW + D(days=1), NOW + D(days=2)
        self.assertEqual(lc.due_date("trialing", t, p), t)
        self.assertEqual(lc.due_date("active", t, p), p)
        self.assertIsNone(lc.due_date("cancelled", t, p))


class Payments(unittest.TestCase):
    def test_early_payment_adds_to_remaining_time(self):
        end = NOW + D(days=10)
        self.assertEqual(lc.extend_period(end, NOW, "monthly"), end + D(days=30))

    def test_late_payment_starts_today(self):
        self.assertEqual(lc.extend_period(NOW - D(days=3), NOW, "monthly"), NOW + D(days=30))

    def test_first_payment_and_annual(self):
        self.assertEqual(lc.extend_period(None, NOW, "annual"), NOW + D(days=365))

    def test_bad_cycle(self):
        with self.assertRaises(ValueError):
            lc.extend_period(None, NOW, "weekly")

    def test_amounts(self):
        self.assertEqual(lc.invoice_amount(250000, 2500000, "monthly"), 250000)
        self.assertEqual(lc.invoice_amount(250000, 2500000, "annual"), 2500000)
        with self.assertRaises(ValueError):
            lc.invoice_amount(1, 2, "x")


class Reminders(unittest.TestCase):
    def test_none_until_a_week_out(self):
        self.assertEqual(lc.reminders_due(NOW + D(days=8), NOW, set()), [])

    def test_each_offset_once(self):
        due = NOW + D(days=7)
        self.assertEqual(lc.reminders_due(due, NOW, set()), [7])
        self.assertEqual(lc.reminders_due(due, NOW, {7}), [])
        self.assertEqual(lc.reminders_due(due, NOW + D(days=4), {7}), [3])
        self.assertEqual(lc.reminders_due(due, NOW + D(days=6), {7, 3}), [1])
        self.assertEqual(lc.reminders_due(due, NOW + D(days=7), {7, 3, 1}), [0])
        self.assertEqual(lc.reminders_due(due, NOW + D(days=9), {7, 3, 1, 0}), [])

    def test_no_burst_after_an_outage(self):
        self.assertEqual(lc.reminders_due(NOW - D(days=2), NOW, set()), [0])

    def test_no_due_date(self):
        self.assertEqual(lc.reminders_due(None, NOW, set()), [])


if __name__ == "__main__":
    unittest.main()
