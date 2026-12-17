import unittest
from datetime import date

from app.marketplace import payout_rules as pr
from app.marketplace import statement_rules as s

V = {"a": {"name": "Alpha", "commission_bps": 1000}, "b": {"name": "Beta", "commission_bps": 0}}


class Statements(unittest.TestCase):
    def test_commission_and_net(self):
        r = s.build_statements([{"vendor_id": "a", "units": 2, "gross_minor": 10005}, {"vendor_id": "a", "units": 1, "gross_minor": 5}], V)
        self.assertEqual(r, [{"vendor_id": "a", "name": "Alpha", "commission_bps": 1000, "units": 3, "gross_minor": 10010, "refund_minor": 0, "commission_minor": 1001, "net_to_seller_minor": 9009}])

    def test_refunds_reduce_commission_base(self):
        r = s.build_statements([{"vendor_id": "a", "units": 1, "gross_minor": 10000, "refund_minor": 4000}], V)[0]
        self.assertEqual((r["commission_minor"], r["net_to_seller_minor"]), (600, 5400))

    def test_refund_beyond_sales_goes_negative_without_commission(self):
        r = s.build_statements([{"vendor_id": "a", "units": 0, "gross_minor": 0, "refund_minor": 500}], V)[0]
        self.assertEqual((r["commission_minor"], r["net_to_seller_minor"]), (0, -500))

    def test_own_and_unknown_vendors_ignored(self):
        self.assertEqual(s.build_statements([{"vendor_id": None, "units": 1, "gross_minor": 100}, {"vendor_id": "zz", "units": 1, "gross_minor": 100}], V), [])

    def test_order_and_totals(self):
        r = s.build_statements([{"vendor_id": "b", "units": 1, "gross_minor": 500}, {"vendor_id": "a", "units": 1, "gross_minor": 900}], V)
        self.assertEqual([x["name"] for x in r], ["Alpha", "Beta"])
        t = s.totals(r)
        self.assertEqual((t["gross_minor"], t["commission_minor"], t["net_to_seller_minor"]), (1400, 90, 1310))

    def test_allocate_keeps_the_exact_total(self):
        for total in (1, 2, 99, 100, 1001):
            r = s.allocate(total, {"a": 333, "b": 333, "c": 334, None: 1})
            self.assertEqual(sum(r.values()), total)
        self.assertEqual(s.allocate(0, {"a": 1}), {"a": 0})

    def test_refund_shares_leave_out_own_shop(self):
        r = s.refund_shares([{"vendor_id": "a", "line_minor": 600}, {"vendor_id": None, "line_minor": 400}], 500)
        self.assertEqual(r, {"a": 300})


class Performance(unittest.TestCase):
    def test_rates_and_missing_data(self):
        r = s.performance_row("A", {"new": 1, "accepted": 1, "rejected": 1, "delivered": 5}, 2, 10000, 500)
        self.assertEqual((r["orders"], r["acceptance_rate_pct"], r["delivered_rate_pct"], r["dispute_rate_pct"], r["refund_rate_pct"]), (8, 85.7, 83.3, 25.0, 5.0))
        empty = s.performance_row("B", {}, 0, 0, 0)
        self.assertIsNone(empty["acceptance_rate_pct"])
        self.assertIsNone(empty["refund_rate_pct"])
        self.assertIsNone(empty["dispute_rate_pct"])

    def test_pct(self):
        self.assertEqual(s.pct(1, 3), 33.3)
        self.assertIsNone(s.pct(1, 0))


class Payouts(unittest.TestCase):
    def test_period(self):
        t = date(2026, 10, 23)
        self.assertIsNone(pr.period_problem(date(2026, 10, 1), date(2026, 10, 22), t))
        self.assertIsNotNone(pr.period_problem(date(2026, 10, 1), date(2026, 10, 23), t))
        self.assertIsNotNone(pr.period_problem(date(2026, 10, 5), date(2026, 10, 1), t))

    def test_overlap(self):
        ex = [(date(2026, 10, 1), date(2026, 10, 10))]
        self.assertTrue(pr.overlaps(date(2026, 10, 10), date(2026, 10, 12), ex))
        self.assertFalse(pr.overlaps(date(2026, 10, 11), date(2026, 10, 12), ex))

    def test_transitions_and_reference(self):
        self.assertTrue(pr.can_transition("pending", "paid"))
        self.assertFalse(pr.can_transition("paid", "cancelled"))
        self.assertIsNone(pr.reference_problem("SJK4H2L9QX"))
        self.assertIsNotNone(pr.reference_problem("ab"))
        self.assertIsNotNone(pr.reference_problem("<script>"))


if __name__ == "__main__":
    unittest.main()
