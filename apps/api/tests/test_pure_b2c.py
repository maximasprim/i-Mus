import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("b2c", pathlib.Path(__file__).parent.parent / "app" / "marketplace" / "b2c_rules.py")
b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b)

OK = dict(enabled=True, tenant_enabled=True, payout_status="pending", net_minor=7200, confirm_minor=7200, phone="254712345678", live_statuses=[],
          max_minor=15_000_000, sent_today_minor=0, daily_cap_minor=50_000_000)


def result(code=0, amount=72, receipt="SJK4H2L9QX", oid="o-1"):
    params = [{"Key": "TransactionAmount", "Value": amount}, {"Key": "TransactionReceipt", "Value": receipt}] if code == 0 else []
    return {"Result": {"ResultCode": code, "ResultDesc": "done", "OriginatorConversationID": oid, "ConversationID": "c-1", "ResultParameters": {"ResultParameter": params}}}


class SendRules(unittest.TestCase):
    def test_allowed(self):
        self.assertIsNone(b.send_problem(**OK))

    def test_each_refusal(self):
        for change in ({"enabled": False}, {"tenant_enabled": False}, {"payout_status": "paid"}, {"confirm_minor": 7100}, {"net_minor": 7250, "confirm_minor": 7250},
                       {"phone": None}, {"live_statuses": ["unknown"]}, {"live_statuses": ["succeeded"]}, {"max_minor": 7000}, {"sent_today_minor": 49_999_000}):
            self.assertIsNotNone(b.send_problem(**{**OK, **change}), change)

    def test_failed_attempt_allows_retry(self):
        self.assertIsNone(b.send_problem(**{**OK, "live_statuses": ["failed", "failed"]}))

    def test_confirm_must_be_an_int_equal(self):
        self.assertIsNotNone(b.send_problem(**{**OK, "confirm_minor": "7200"}))


class Helpers(unittest.TestCase):
    def test_phone(self):
        for raw in ("0712345678", "+254712345678", "254 712 345 678", "0112345678"):
            self.assertIn(b.normalize_phone(raw), ("254712345678", "254112345678"))
        for raw in (None, "", "12345", "0612345678", "07123456789"):
            self.assertIsNone(b.normalize_phone(raw))

    def test_whole_shillings_only(self):
        self.assertEqual(b.amount_kes(7200), 72)
        self.assertIsNone(b.amount_kes(7250))
        self.assertIsNone(b.amount_kes(0))
        self.assertIsNone(b.amount_kes(-100))

    def test_originator_ids_are_unique(self):
        self.assertNotEqual(b.new_originator_id(), b.new_originator_id())


class Results(unittest.TestCase):
    def test_success_matches(self):
        p = b.parse_result(result())
        self.assertEqual((p["amount_minor"], p["receipt"], p["originator"]), (7200, "SJK4H2L9QX", "o-1"))
        self.assertEqual(b.result_status(7200, p), "succeeded")

    def test_amount_mismatch_needs_review(self):
        self.assertEqual(b.result_status(7200, b.parse_result(result(amount=73))), "needs_review")

    def test_bad_receipt_needs_review(self):
        self.assertEqual(b.result_status(7200, b.parse_result(result(receipt="x"))), "needs_review")

    def test_failure(self):
        self.assertEqual(b.result_status(7200, b.parse_result(result(code=2001))), "failed")

    def test_malformed(self):
        for bad in (None, {}, {"Result": {}}, {"Result": {"OriginatorConversationID": "x", "ResultCode": "abc"}}, []):
            self.assertIsNone(b.parse_result(bad))

    def test_resolve_only_unsettled(self):
        self.assertTrue(b.can_resolve("unknown") and b.can_resolve("needs_review"))
        self.assertFalse(any(b.can_resolve(s) for s in ("initiated", "accepted", "succeeded", "failed")))


if __name__ == "__main__":
    unittest.main()
