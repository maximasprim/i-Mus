import unittest

from app.marketplace import dispute_rules as r


class Disputes(unittest.TestCase):
    def test_open_validation_and_html_stripped(self):
        c, e = r.validate_open({"reason": "damaged", "message": "<b>The jar</b> arrived broken"})
        self.assertEqual(e, [])
        self.assertEqual(c["message"], "The jar arrived broken")
        self.assertIsNone(r.validate_open({"reason": "nope", "message": "short"})[0])

    def test_unpaid_orders_cannot_be_disputed(self):
        self.assertIsNotNone(r.order_problem("pending_payment"))
        self.assertIsNotNone(r.order_problem("cancelled"))
        self.assertIsNone(r.order_problem("delivered"))

    def test_flow(self):
        self.assertTrue(r.can_transition("open", "seller_replied"))
        self.assertFalse(r.can_transition("seller_replied", "seller_replied"))
        self.assertTrue(r.can_transition("seller_replied", "resolved_refund"))
        self.assertTrue(r.is_final("resolved_no_action"))
        self.assertFalse(r.can_transition("resolved_refund", "resolved_no_action"))

    def test_reply_and_resolution(self):
        self.assertIsNone(r.validate_reply("hi")[0])
        self.assertEqual(r.validate_reply(" We will resend it ")[0], "We will resend it")
        self.assertEqual(r.validate_resolution("refund", "Photos show damage")[0]["status"], "resolved_refund")
        self.assertIsNone(r.validate_resolution("delete", "xx")[0])
        self.assertIsNone(r.validate_resolution("refund", "")[0])


if __name__ == "__main__":
    unittest.main()
