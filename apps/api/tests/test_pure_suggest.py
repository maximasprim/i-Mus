import unittest

from app.ai import action_rules as r

P = [("1", "Tomatoes"), ("2", "Cherry Tomatoes"), ("3", "Onions"), ("4", "Red Onions")]


class Suggest(unittest.TestCase):
    def test_validation(self):
        ok, _ = r.validate_suggestion({"action": "adjust_stock", "product_name": " Onions ", "delta": -5, "reason": "damaged"})
        self.assertEqual(ok, {"action": "adjust_stock", "product_name": "Onions", "delta": -5, "reason": "damaged"})
        self.assertEqual(r.validate_suggestion({"action": "none"})[0], {"action": "none"})
        for bad in ({"action": "set_price", "product_name": "x"}, {"action": "adjust_stock", "product_name": "x", "delta": 0},
                    {"action": "adjust_stock", "product_name": "x", "delta": True}, {"action": "adjust_stock", "product_name": "x", "delta": 10**9},
                    {"action": "set_product_status", "product_name": "x", "status": "published"}, {"action": "adjust_stock", "delta": 3}, "text"):
            self.assertIsNone(r.validate_suggestion(bad)[0], bad)

    def test_exact_match_wins_over_longer_names(self):
        self.assertEqual(r.match_product("tomatoes", P), ("1", []))
        self.assertEqual(r.match_product("Onions", P), ("3", []))

    def test_unique_partial_and_ambiguous(self):
        self.assertEqual(r.match_product("cherry", P), ("2", []))
        pid, cands = r.match_product("red", [("1", "Red Onions"), ("2", "Red Apples")])
        self.assertIsNone(pid)
        self.assertEqual([c[1] for c in cands], ["Red Apples", "Red Onions"])

    def test_no_match_and_empty(self):
        self.assertEqual(r.match_product("mangoes", P), (None, []))
        self.assertEqual(r.match_product("  ", P), (None, []))


if __name__ == "__main__":
    unittest.main()
