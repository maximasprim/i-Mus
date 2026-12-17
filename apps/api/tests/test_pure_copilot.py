import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai import copilot_rules as c  # noqa: E402

TODAY = date(2026, 10, 18)  # a Sunday


class Copilot(unittest.TestCase):
    def test_periods(self):
        self.assertEqual(c.resolve_period("today", TODAY), (TODAY, TODAY))
        self.assertEqual(c.resolve_period("yesterday", TODAY), (date(2026, 10, 17), date(2026, 10, 17)))
        self.assertEqual(c.resolve_period("last_7_days", TODAY), (date(2026, 10, 12), TODAY))
        self.assertEqual(c.resolve_period("last_week", TODAY), (date(2026, 10, 5), date(2026, 10, 11)))
        self.assertEqual(c.resolve_period("this_month", TODAY), (date(2026, 10, 1), TODAY))
        self.assertEqual(c.resolve_period("last_month", TODAY), (date(2026, 9, 1), date(2026, 9, 30)))
        self.assertEqual(c.resolve_period("last_month", date(2026, 1, 15)), (date(2025, 12, 1), date(2025, 12, 31)))
        self.assertIsNone(c.resolve_period("next_week", TODAY))

    def test_last_week_on_a_monday(self):
        self.assertEqual(c.resolve_period("last_week", date(2026, 10, 12)), (date(2026, 10, 5), date(2026, 10, 11)))

    def test_plan_validation(self):
        p, why = c.validate_plan({"tool": "top_products", "args": {"period": "last_week", "limit": 5}})
        self.assertEqual((p, why), ({"tool": "top_products", "args": {"period": "last_week", "limit": 5}}, None))
        self.assertEqual(c.validate_plan({"tool": "low_stock"})[0]["args"], {"threshold": 5})   # defaults filled
        self.assertEqual(c.validate_plan({"tool": "none"})[0]["tool"], "none")
        for bad in (None, [], {}, {"tool": "drop_tables"}, {"tool": "sales_summary", "args": {"period": "forever"}},
                    {"tool": "top_products", "args": {"limit": 999}}, {"tool": "top_products", "args": {"limit": "5"}},
                    {"tool": "top_products", "args": {"limit": True}}):
            self.assertIsNone(c.validate_plan(bad)[0], bad)

    def test_unknown_args_are_ignored_not_passed_on(self):
        p, _ = c.validate_plan({"tool": "low_stock", "args": {"threshold": 3, "sql": "select 1"}})
        self.assertEqual(p["args"], {"threshold": 3})

    def test_catalogue_text_lists_every_tool(self):
        t = c.tool_catalogue_text()
        for name in c.TOOLS:
            self.assertIn(name, t)

    def test_forecast_horizon_is_a_fixed_choice(self):
        self.assertEqual(c.validate_plan({"tool": "demand_forecast", "args": {"horizon": 30}})[0]["args"], {"horizon": 30})
        self.assertEqual(c.validate_plan({"tool": "demand_forecast"})[0]["args"], {"horizon": 14})
        for bad in (5, "14", True, 365):
            self.assertIsNone(c.validate_plan({"tool": "demand_forecast", "args": {"horizon": bad}})[0], bad)

    def test_listing_issues(self):
        self.assertEqual(c.listing_issues("", 0), ["no description", "no photo"])
        self.assertEqual(c.listing_issues("short", 2), ["description is very short"])
        self.assertEqual(c.listing_issues("x" * 60, 1), [])

    def test_reorder_advice(self):
        self.assertIsNone(c.reorder_advice(2, 30, 10))      # too few sales to say anything
        self.assertIsNone(c.reorder_advice(10, 0, 10))
        a = c.reorder_advice(60, 30, 10)                     # 2 a day, 5 days of stock left
        self.assertEqual(a["units_per_day"], 2.0)
        self.assertEqual(a["days_of_stock_left"], 5.0)
        self.assertTrue(a["reorder_now"])
        self.assertEqual(a["suggested_quantity"], 2 * 44 - 10)
        b = c.reorder_advice(30, 30, 100)                    # plenty in stock
        self.assertFalse(b["reorder_now"])
        self.assertEqual(b["suggested_quantity"], 0)

    def test_history(self):
        self.assertFalse(c.history_is_enough(None))
        self.assertFalse(c.history_is_enough(13))
        self.assertTrue(c.history_is_enough(14))

    def test_grounding(self):
        facts = '{"net": "KES 12,500.00", "growth_pct": 12.5, "orders": 7}'
        self.assertEqual(c.ungrounded_numbers("You made KES 12,500 and grew 12.5% over 7 orders.", facts), [])
        self.assertEqual(c.ungrounded_numbers("You made KES 99,000.", facts), ["99000"])
        self.assertEqual(c.ungrounded_numbers("About 3 products are low, 12 in total.", facts), [])   # small counts allowed
        self.assertEqual(c.ungrounded_numbers("Sales grew 45.5%.", facts), ["45.5"])

    def test_answer_validation(self):
        self.assertEqual(c.validate_answer({"answer": " <b>Sales</b> were fine. "})[0], {"answer": "Sales were fine."})
        for bad in (None, {}, {"answer": ""}, {"answer": 5}):
            self.assertIsNone(c.validate_answer(bad)[0], bad)


if __name__ == "__main__":
    unittest.main()
