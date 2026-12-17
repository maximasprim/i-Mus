import importlib.util
import pathlib
import unittest
import uuid
from datetime import datetime

_spec = importlib.util.spec_from_file_location("pv", pathlib.Path(__file__).parent.parent / "app" / "privacy" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Erase(unittest.TestCase):
    def test_stand_ins_are_unique_and_fit(self):
        a, b = r.erased_phone(uuid.uuid4()), r.erased_phone(uuid.uuid4())
        self.assertNotEqual(a, b)
        self.assertLessEqual(len(a), 20)
        self.assertTrue(r.is_erased(a) and not r.is_erased("0712345678") and not r.is_erased(None))

    def test_open_orders_block_erasure(self):
        self.assertIsNone(r.erase_problem(["delivered", "cancelled", "refunded"]))
        self.assertIsNone(r.erase_problem([]))
        p = r.erase_problem(["delivered", "processing", "pending_payment"])
        self.assertIn("pending payment", p)
        self.assertIn("processing", p)

    def test_delivery_keeps_only_the_method(self):
        self.assertEqual(r.scrub_delivery({"method": "delivery", "town": "Nairobi", "address_line": "x", "instructions": "gate 3"}), {"method": "delivery", "erased": True})
        self.assertEqual(r.scrub_delivery(None), {"erased": True})


class Retention(unittest.TestCase):
    def test_validation(self):
        for ok in (0, 12, 60, 120):
            self.assertIsNone(r.retention_problem(ok), ok)
        for bad in (1, 11, 121, -5, True, "60", 6.5):
            self.assertIsNotNone(r.retention_problem(bad), bad)

    def test_parse_ignores_junk(self):
        self.assertEqual(r.parse_retention({"pii_retention_months": 60}), 60)
        self.assertEqual(r.parse_retention({"pii_retention_months": 3}), 0)
        self.assertEqual(r.parse_retention({"pii_retention_months": True}), 0)
        self.assertEqual(r.parse_retention(None), 0)

    def test_cutoff(self):
        now = datetime(2026, 11, 6)
        self.assertIsNone(r.cutoff(now, 0))
        self.assertEqual((now - r.cutoff(now, 12)).days, 365)


class Accounts(unittest.TestCase):
    def test_blockers(self):
        self.assertEqual(r.deletion_blocked_reasons([], None), [])
        self.assertEqual(len(r.deletion_blocked_reasons(["Farm", "Shoes"], "superadmin")), 3)

    def test_deleted_email_is_not_deliverable(self):
        e = r.deleted_email(uuid.uuid4())
        self.assertTrue(e.endswith(".invalid"))
        self.assertNotEqual(e, r.deleted_email(uuid.uuid4()))


if __name__ == "__main__":
    unittest.main()
