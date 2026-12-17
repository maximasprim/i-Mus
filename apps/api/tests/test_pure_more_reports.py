import importlib.util
import pathlib
import unittest
from datetime import date

_spec = importlib.util.spec_from_file_location("mr", pathlib.Path(__file__).parent.parent / "app" / "analytics" / "more_rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Margin(unittest.TestCase):
    def test_only_costed_products_count(self):
        m = r.margin_rows([{"name": "A", "units": 2, "revenue_minor": 1000, "unit_cost_minor": 300}, {"name": "B", "units": 1, "revenue_minor": 500, "unit_cost_minor": None}])
        self.assertEqual(m["profit_minor"], 400)
        self.assertEqual(m["margin_pct"], 40.0)
        self.assertEqual(m["products_without_cost"], 1)
        self.assertIsNone(m["rows"][-1]["margin_pct"])

    def test_nothing_costed(self):
        m = r.margin_rows([{"name": "B", "units": 1, "revenue_minor": 500, "unit_cost_minor": None}])
        self.assertIsNone(m["margin_pct"])

    def test_loss_is_negative(self):
        m = r.margin_rows([{"name": "A", "units": 1, "revenue_minor": 100, "unit_cost_minor": 150}])
        self.assertEqual(m["rows"][0]["profit_minor"], -50)


class Customers(unittest.TestCase):
    def test_repeat_and_value(self):
        c = r.customer_stats([("a", 1000), ("a", 3000), ("b", 2000)])
        self.assertEqual((c["customers"], c["repeat_customers"], c["repeat_rate_pct"]), (2, 1, 50.0))
        self.assertEqual(c["average_order_minor"], 2000)
        self.assertEqual(c["lifetime_value_estimate_minor"], 3000)
        self.assertEqual(c["top_customers"][0]["customer"], "a")

    def test_empty(self):
        c = r.customer_stats([])
        self.assertIsNone(c["repeat_rate_pct"])
        self.assertIsNone(c["lifetime_value_estimate_minor"])


class Turnover(unittest.TestCase):
    def test_values(self):
        self.assertEqual(r.turnover(30, 10, 30), {"turnover": 3.0, "days_of_cover": 10.0})

    def test_no_stock_or_no_sales(self):
        self.assertEqual(r.turnover(5, 0, 30), {"turnover": None, "days_of_cover": None})
        self.assertIsNone(r.turnover(0, 5, 30)["days_of_cover"])


class Spread(unittest.TestCase):
    def test_hours(self):
        s = r.spread([3600, 7200, 10800])
        self.assertEqual((s["count"], s["median_hours"], s["average_hours"]), (3, 2.0, 2.0))

    def test_even_median_and_empty(self):
        self.assertEqual(r.spread([3600, 7200])["median_hours"], 1.5)
        self.assertIsNone(r.spread([])["median_hours"])


class Suppliers(unittest.TestCase):
    def test_timing_and_fill(self):
        row = r.supplier_row("S", [
            {"status": "closed", "total_cost_minor": 1000, "expected_date": date(2026, 10, 10), "closed_on": date(2026, 10, 9), "ordered": 10, "received": 10},
            {"status": "closed", "total_cost_minor": 500, "expected_date": date(2026, 10, 10), "closed_on": date(2026, 10, 12), "ordered": 10, "received": 5},
            {"status": "draft", "total_cost_minor": 999, "expected_date": None, "closed_on": None, "ordered": 3, "received": 0},
        ])
        self.assertEqual(row["on_time_pct"], 50.0)
        self.assertEqual(row["fill_rate_pct"], 75.0)
        self.assertEqual(row["spend_minor"], 1500)  # drafts are not spend

    def test_nothing_to_judge(self):
        self.assertIsNone(r.supplier_row("S", [])["on_time_pct"])


class Reconcile(unittest.TestCase):
    def test_agrees(self):
        self.assertTrue(r.reconciliation(100, 0, 100, 0, 0, [], [])["agrees"])

    def test_difference_or_lists_disagree(self):
        self.assertFalse(r.reconciliation(100, 0, 150, 0, 0, [], [])["agrees"])
        self.assertFalse(r.reconciliation(100, 0, 100, 1, 50, [], [])["agrees"])
        self.assertFalse(r.reconciliation(100, 0, 100, 0, 0, [{"order": 1}], [])["agrees"])


class Misc(unittest.TestCase):
    def test_pct_and_micros(self):
        self.assertIsNone(r.pct(1, 0))
        self.assertEqual(r.pct(1, 3), 33.3)
        self.assertEqual(r.micros_to_usd(1_500_000), 1.5)


if __name__ == "__main__":
    unittest.main()
