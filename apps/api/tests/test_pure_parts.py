import unittest

from app.marketplace import part_rules as r


class Parts(unittest.TestCase):
    def test_group_lines_only_sellers(self):
        g = r.group_lines([
            {"vendor_id": "a", "name": "Jam", "quantity": 2, "unit_price_minor": 500},
            {"vendor_id": "a", "name": "Honey", "quantity": 1, "unit_price_minor": 900, "variant_label": "500g"},
            {"vendor_id": None, "name": "Shop item", "quantity": 1, "unit_price_minor": 100},
            {"vendor_id": "b", "name": "Tea", "quantity": 3, "unit_price_minor": 100},
        ])
        self.assertEqual(set(g), {"a", "b"})
        self.assertEqual((g["a"]["gross_minor"], g["a"]["units"]), (1900, 3))
        self.assertEqual(g["b"]["lines"][0]["line_total_minor"], 300)

    def test_flow(self):
        self.assertTrue(r.can_transition("new", "accepted"))
        self.assertFalse(r.can_transition("new", "shipped"))
        self.assertFalse(r.can_transition("rejected", "accepted"))
        self.assertFalse(r.can_transition("delivered", "shipped"))

    def test_problems(self):
        self.assertIsNotNone(r.transition_problem("new", "accepted", "pending_payment", ""))
        self.assertIsNotNone(r.transition_problem("new", "rejected", "paid", ""))
        self.assertIsNone(r.transition_problem("new", "rejected", "paid", "Out of stock"))
        self.assertIsNone(r.transition_problem("accepted", "packed", "paid", ""))
        self.assertIsNotNone(r.transition_problem("new", "flying", "paid", ""))

    def test_note_cleaned(self):
        self.assertEqual(r.clean_note("  <b>Out</b>   of stock "), "Out of stock")

    def test_customer_details_shared_only_after_accept(self):
        self.assertNotIn("new", r.SHARES_CUSTOMER_DETAILS)
        self.assertIn("accepted", r.SHARES_CUSTOMER_DETAILS)


if __name__ == "__main__":
    unittest.main()
