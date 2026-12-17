import importlib.util
import pathlib
import unittest
from datetime import date

_spec = importlib.util.spec_from_file_location("ctl", pathlib.Path(__file__).parent.parent / "app" / "controls" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)
A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


class Settings(unittest.TestCase):
    def test_defaults_fill_in(self):
        self.assertEqual(r.validate("maintenance", {"enabled": True}), ({"enabled": True, "message": ""}, None))

    def test_unknown_key_field_and_types(self):
        self.assertIsNotNone(r.validate("nope", {})[1])
        self.assertIsNotNone(r.validate("signups_open", {"open": "yes"})[1])
        self.assertIsNotNone(r.validate("signups_open", {"open": True, "x": 1})[1])
        self.assertIsNotNone(r.validate("signups_open", [])[1])
        self.assertIsNotNone(r.validate("maintenance", {"enabled": True, "message": "x" * 301})[1])

    def test_announcement(self):
        self.assertIsNotNone(r.validate("announcement", {"active": True})[1])  # needs text
        self.assertIsNotNone(r.validate("announcement", {"active": True, "text": "hi", "level": "loud"})[1])
        self.assertIsNotNone(r.validate("announcement", {"text": "hi", "until": "soon"})[1])
        ok, p = r.validate("announcement", {"active": True, "text": " Planned work ", "until": "2026-12-01"})
        self.assertIsNone(p)
        self.assertEqual(ok["text"], "Planned work")

    def test_visibility_window(self):
        a = {"active": True, "text": "x", "until": "2026-12-01"}
        self.assertTrue(r.announcement_visible(a, date(2026, 12, 1)))
        self.assertFalse(r.announcement_visible(a, date(2026, 12, 2)))
        self.assertFalse(r.announcement_visible({**a, "active": False}, date(2026, 11, 1)))
        self.assertTrue(r.announcement_visible({"active": True, "text": "x", "until": None}, date(2030, 1, 1)))

    def test_currencies(self):
        self.assertIsNone(r.validate("currencies", {"supported": ["KES", "USD", "KES"], "default": "KES"})[1])
        self.assertEqual(r.validate("currencies", {"supported": ["KES", "USD", "KES"], "default": "KES"})[0]["supported"], ["KES", "USD"])
        for bad in ({"supported": [], "default": "KES"}, {"supported": ["kes"], "default": "kes"}, {"supported": ["KES"], "default": "USD"}, {"supported": "KES", "default": "KES"}):
            self.assertIsNotNone(r.validate("currencies", bad)[1], bad)


class Flags(unittest.TestCase):
    def test_key_and_values(self):
        self.assertEqual(r.flag_problems("new_checkout", 50, [A], [], "d"), [])
        self.assertTrue(r.flag_problems("Bad Key", 50, [], [], ""))
        self.assertTrue(r.flag_problems("abc", 101, [], [], ""))
        self.assertTrue(r.flag_problems("abc", True, [], [], ""))
        self.assertTrue(r.flag_problems("abc", 5, ["not-an-id"], [], ""))

    def test_kill_switch_beats_everything(self):
        self.assertFalse(r.flag_on("k", False, 100, [A], [], A))

    def test_deny_beats_allow_and_allow_beats_percentage(self):
        self.assertFalse(r.flag_on("k", True, 100, [A], [A], A))
        self.assertTrue(r.flag_on("k", True, 0, [A], [], A))
        self.assertFalse(r.flag_on("k", True, 0, [], [], B))

    def test_rollout_is_stable_and_monotonic(self):
        self.assertEqual(r.bucket("k", A), r.bucket("k", A))
        self.assertTrue(r.flag_on("k", True, 100, [], [], B))
        for pct in range(0, 101, 10):  # a shop that has the flag at x% still has it at a higher %
            if r.flag_on("k", True, pct, [], [], A):
                self.assertTrue(r.flag_on("k", True, min(100, pct + 10), [], [], A))

    def test_rollout_is_roughly_the_percentage(self):
        import uuid
        on = sum(r.flag_on("k", True, 30, [], [], str(uuid.UUID(int=i * 7919))) for i in range(2000))
        self.assertTrue(500 < on < 700, on)


if __name__ == "__main__":
    unittest.main()
