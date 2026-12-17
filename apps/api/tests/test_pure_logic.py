"""Standard-library tests: run with `python -m unittest discover -s tests -p 'test_pure_*.py'`."""
import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("rules", pathlib.Path(__file__).parent.parent / "app" / "payments" / "rules.py")
rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rules)


class Refunds(unittest.TestCase):
    def test_ok(self):
        self.assertIsNone(rules.refund_block_reason("paid", 15000, 0, 15000))

    def test_zero_or_negative(self):
        self.assertIsNotNone(rules.refund_block_reason("paid", 15000, 0, 0))
        self.assertIsNotNone(rules.refund_block_reason("paid", 15000, 0, -5))

    def test_nothing_paid(self):
        self.assertIn("No payment", rules.refund_block_reason("paid", 0, 0, 100))

    def test_unpaid_states_refused(self):
        for s in ("pending_payment", "payment_processing", "refunded", "return_requested", "dispatched"):
            self.assertIsNotNone(rules.refund_block_reason(s, 100, 0, 50), s)

    def test_cancelled_after_late_payment_is_refundable(self):
        self.assertIsNone(rules.refund_block_reason("cancelled", 100, 0, 100))

    def test_cannot_exceed_remaining(self):
        self.assertIsNone(rules.refund_block_reason("partially_refunded", 1000, 400, 600))
        self.assertIsNotNone(rules.refund_block_reason("partially_refunded", 1000, 400, 601))

    def test_refundable_never_negative(self):
        self.assertEqual(rules.refundable_minor(100, 150), 0)

    def test_final_status(self):
        self.assertEqual(rules.refund_final_status(1000, 1000), "refunded")
        self.assertEqual(rules.refund_final_status(1000, 999), "partially_refunded")


class Sales(unittest.TestCase):
    def test_receipt_shape(self):
        self.assertTrue(rules.sale_entry_valid(100, "QGR7ABC123"))
        for bad in (None, "", "qgr7abc123", "SHORT", "QGR7ABC1234", "QGR7ABC12!"):
            self.assertFalse(rules.sale_entry_valid(100, bad), bad)
        self.assertFalse(rules.sale_entry_valid(0, "QGR7ABC123"))


if __name__ == "__main__":
    unittest.main()


class RestockRuleTests(unittest.TestCase):
    def test_restock_rule(self):
        self.assertIsNone(rules.restock_block_reason("refunded", 2, 0))
        self.assertIsNotNone(rules.restock_block_reason("partially_refunded", 2, 0))
        self.assertIsNotNone(rules.restock_block_reason("refunded", 0, 0))
        self.assertIsNotNone(rules.restock_block_reason("refunded", 2, 2))
        self.assertIsNone(rules.restock_block_reason("refunded", 3, 1))
