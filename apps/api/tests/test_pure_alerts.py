import unittest
from datetime import datetime, timedelta, timezone

from app.worker import alerts as a

NOW = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)


class TestAlerts(unittest.TestCase):
    def test_quiet_pass_has_no_problems(self):
        self.assertEqual(a.problems({"tenant_errors": 0, "orders_expired": 5, "payments_failed": 2}), {})

    def test_problems_picked_out(self):
        self.assertEqual(a.problems({"tenant_errors": 2, "payments_needs_review": 1, "emails_sent": 9}), {"tenant_errors": 2, "payments_needs_review": 1})

    def test_alert_once_an_hour(self):
        found = {"tenant_errors": 1}
        self.assertTrue(a.should_alert(found, None, NOW))
        self.assertFalse(a.should_alert(found, NOW - timedelta(minutes=30), NOW))
        self.assertTrue(a.should_alert(found, NOW - timedelta(hours=1), NOW))

    def test_nothing_to_say_means_no_alert(self):
        self.assertFalse(a.should_alert({}, None, NOW))

    def test_a_crash_alerts_even_with_no_counts(self):
        self.assertTrue(a.should_alert({}, None, NOW, crashed=True))

    def test_message_mentions_each_problem_and_the_crash(self):
        subject, body = a.message({"payments_needs_review": 3}, crashed="ValueError: boom")
        self.assertIn("3 M-Pesa payments", body)
        self.assertIn("ValueError: boom", body)
        self.assertTrue(subject)


if __name__ == "__main__":
    unittest.main()
