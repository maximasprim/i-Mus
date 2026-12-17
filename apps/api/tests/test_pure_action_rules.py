import importlib.util
import pathlib
import unittest
from datetime import datetime, timedelta

_spec = importlib.util.spec_from_file_location("ar", pathlib.Path(__file__).parent.parent / "app" / "ai" / "action_rules.py")
ar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ar)

PID = "6f1c1d9e-2f43-4a53-8f55-0d2c9c1f0a11"
NOW = datetime(2026, 10, 21, 12, 0)


class ActionRuleTests(unittest.TestCase):
    def test_stock_action_validation(self):
        ok, _ = ar.validate_action("adjust_stock", {"product_id": PID, "delta": 5})
        self.assertEqual(ok["delta"], 5)
        self.assertTrue(ok["reason"])
        for bad in (0, "5", 5.5, True, ar.MAX_DELTA + 1, -ar.MAX_DELTA - 1, None):
            self.assertIsNone(ar.validate_action("adjust_stock", {"product_id": PID, "delta": bad})[0], bad)
        self.assertIsNone(ar.validate_action("adjust_stock", {"product_id": "x", "delta": 1})[0])
        self.assertIsNone(ar.validate_action("adjust_stock", {"product_id": PID, "delta": 1, "variant_id": "x"})[0])
        self.assertIn("variant_id", ar.validate_action("adjust_stock", {"product_id": PID, "delta": 1, "variant_id": PID})[0])

    def test_status_action_only_hides(self):
        self.assertEqual(ar.validate_action("set_product_status", {"product_id": PID, "status": "archived"})[0]["status"], "archived")
        self.assertIsNone(ar.validate_action("set_product_status", {"product_id": PID, "status": "published"})[0])

    def test_unknown_action_and_bad_args(self):
        self.assertIsNone(ar.validate_action("refund_order", {"product_id": PID})[0])
        self.assertIsNone(ar.validate_action("adjust_stock", "nope")[0])

    def test_confirm_rules(self):
        later = NOW + timedelta(minutes=5)
        self.assertIsNone(ar.confirm_block_reason("proposed", later, NOW, "u1", "u1"))
        self.assertIsNotNone(ar.confirm_block_reason("executed", later, NOW, "u1", "u1"))
        self.assertIsNotNone(ar.confirm_block_reason("cancelled", later, NOW, "u1", "u1"))
        self.assertIsNotNone(ar.confirm_block_reason("proposed", later, NOW, "u1", "u2"))
        self.assertIsNotNone(ar.confirm_block_reason("proposed", NOW, NOW, "u1", "u1"))
        self.assertEqual(ar.expires_at(NOW) - NOW, ar.TTL)
