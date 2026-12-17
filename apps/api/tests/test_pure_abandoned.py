import importlib.util
import pathlib
import unittest
from datetime import datetime, timedelta

_spec = importlib.util.spec_from_file_location("ab", pathlib.Path(__file__).parent.parent / "app" / "abandoned" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)
NOW = datetime(2026, 11, 6, 12, 0)


class Settings(unittest.TestCase):
    def test_off_by_default_and_clamped(self):
        self.assertFalse(r.parse_settings(None, 120)["enabled"])
        self.assertFalse(r.parse_settings({"abandoned_reminders": "yes"}, 120)["enabled"])
        self.assertEqual(r.parse_settings({"abandoned_reminders": True}, 120)["delay_minutes"], 30)
        self.assertEqual(r.parse_settings({"abandoned_delay_minutes": 1}, 120)["delay_minutes"], 10)
        self.assertEqual(r.parse_settings({"abandoned_delay_minutes": 500}, 120)["delay_minutes"], 105)
        self.assertEqual(r.parse_settings({"abandoned_delay_minutes": True}, 120)["delay_minutes"], 30)

    def test_problems(self):
        self.assertIsNone(r.settings_problem(True, 30, 120))
        for bad in ((1, 30), (True, 5), (True, 106), (True, "30"), (True, True)):
            self.assertIsNotNone(r.settings_problem(*bad, 120), bad)


class Due(unittest.TestCase):
    def d(self, minutes_old, **kw):
        a = dict(status="pending_payment", email="a@b.co", already_reminded=False)
        a.update(kw)
        return r.due(a["status"], a["email"], a["already_reminded"], NOW - timedelta(minutes=minutes_old), NOW, 30, 120)

    def test_window(self):
        self.assertFalse(self.d(10))   # still paying
        self.assertTrue(self.d(30))
        self.assertTrue(self.d(119))
        self.assertFalse(self.d(120))  # already expired
        self.assertFalse(self.d(500))

    def test_other_conditions(self):
        self.assertFalse(self.d(60, status="paid"))
        self.assertFalse(self.d(60, email=None))
        self.assertFalse(self.d(60, already_reminded=True))


class Text(unittest.TestCase):
    def test_hold_left(self):
        self.assertEqual(r.hold_left_minutes(NOW - timedelta(minutes=45), NOW, 120), 75)
        self.assertEqual(r.hold_left_minutes(NOW - timedelta(minutes=999), NOW, 120), 0)

    def test_human_wait(self):
        self.assertEqual((r.human_wait(45), r.human_wait(60), r.human_wait(75), r.human_wait(120)), ("45 minutes", "1 hour", "1 hour 15 minutes", "2 hours"))


if __name__ == "__main__":
    unittest.main()
