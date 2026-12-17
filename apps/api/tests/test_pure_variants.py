import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.variants import rules as r  # noqa: E402


class Variants(unittest.TestCase):
    def test_normalize(self):
        o, p = r.normalize_options({" Size ": " M ", "Colour": "Red"})
        self.assertIsNone(p)
        self.assertEqual(o, {"Size": "M", "Colour": "Red"})

    def test_normalize_rejects(self):
        for bad in (None, {}, [], {"": "x"}, {"Size": ""}, {"a": "1", "A": "2"}, {"a": "1", "b": "2", "c": "3", "d": "4"}, {"x" * 41: "1"}):
            self.assertIsNotNone(r.normalize_options(bad)[1], bad)

    def test_key_is_order_and_case_insensitive(self):
        self.assertEqual(r.combo_key({"Size": "M", "Colour": "Red"}), r.combo_key({"colour": "red", "SIZE": "m"}))

    def test_duplicate_and_names(self):
        ex = [{"Size": "M", "Colour": "Red"}]
        self.assertTrue(r.duplicate(ex, {"colour": "RED", "size": "m"}))
        self.assertFalse(r.duplicate(ex, {"Size": "L", "Colour": "Red"}))
        self.assertIsNone(r.consistent_names(ex, {"size": "L", "colour": "Blue"}))
        self.assertIsNotNone(r.consistent_names(ex, {"Size": "L"}))
        self.assertIsNone(r.consistent_names([], {"Anything": "1"}))

    def test_price(self):
        self.assertEqual(r.price_for(1000, None), 1000)
        self.assertEqual(r.price_for(1000, 0), 0)
        self.assertEqual(r.price_for(1000, 1500), 1500)
        self.assertIsNone(r.price_problem(None))
        self.assertIsNone(r.price_problem(0))
        for bad in (-1, 1.5, "5", True, 10**9):
            self.assertIsNotNone(r.price_problem(bad), bad)

    def test_pick(self):
        vs = [
            {"id": "a", "options": {"Size": "M"}, "is_active": True},
            {"id": "b", "options": {"Size": "L"}, "is_active": False},
        ]
        self.assertEqual(r.pick(vs, {"size": " m "})["id"], "a")
        self.assertIsNone(r.pick(vs, {"Size": "L"}))  # inactive
        self.assertIsNone(r.pick(vs, {"Size": "XL"}))
        self.assertIsNone(r.pick(vs, None))

    def test_matrix(self):
        vs = [
            {"options": {"Size": "M", "Colour": "Red"}}, {"options": {"Size": "L", "Colour": "Red"}},
            {"options": {"Size": "S", "Colour": "Blue"}, "is_active": False},
        ]
        self.assertEqual(r.option_matrix(vs), {"Size": ["M", "L"], "Colour": ["Red"]})

    def test_label(self):
        self.assertEqual(r.label({"Size": "M", "Colour": "Red"}), "M / Red")


if __name__ == "__main__":
    unittest.main()
