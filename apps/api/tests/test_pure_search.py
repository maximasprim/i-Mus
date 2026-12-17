import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("sr", pathlib.Path(__file__).parent.parent / "app" / "catalog" / "search_rules.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)


class Tokens(unittest.TestCase):
    def test_words(self):
        self.assertEqual(sr.tokens("Fresh, Tomatoes!"), ["fresh", "tomatoes"])
        self.assertEqual(sr.tokens("a a b"), ["a", "b"])
        self.assertEqual(sr.tokens(None), [])
        self.assertEqual(len(sr.tokens("a b c d e f g h")), 6)

    def test_like_escape(self):
        self.assertEqual(sr.escape_like("50%_off\\"), "50\\%\\_off\\\\")


class Sorting(unittest.TestCase):
    def test_pick(self):
        self.assertEqual(sr.pick_sort(None, True), "relevance")
        self.assertEqual(sr.pick_sort(None, False), "newest")
        self.assertEqual(sr.pick_sort("relevance", False), "newest")
        self.assertEqual(sr.pick_sort("price_asc", False), "price_asc")
        self.assertEqual(sr.pick_sort("bogus", True), "relevance")


class Prices(unittest.TestCase):
    def test_problems(self):
        self.assertIsNone(sr.price_problem(None, None))
        self.assertIsNone(sr.price_problem(0, 100))
        self.assertIsNotNone(sr.price_problem(-1, None))
        self.assertIsNotNone(sr.price_problem(200, 100))
        self.assertIsNotNone(sr.price_problem(None, sr.MAX_PRICE_MINOR + 1))


class Attrs(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(sr.parse_attr_filters(["Grade:A", "colour: Red "]), ([("grade", "a"), ("colour", "red")], None))
        self.assertEqual(sr.parse_attr_filters(None), ([], None))

    def test_bad(self):
        for raw in (["nocolon"], ["1x:a"], ["grade:"], ["a b:c"], ["x:" + "y" * 121], [f"c{i}:v" for i in range(6)]):
            out, err = sr.parse_attr_filters(raw)
            self.assertEqual(out, [])
            self.assertIsNotNone(err, raw)


class Typos(unittest.TestCase):
    VOCAB = sr.vocabulary(["Fresh Tomatoes", "Sukuma Wiki", "Red Onions"])

    def test_fixes(self):
        self.assertEqual(sr.did_you_mean("tomatos", self.VOCAB), "tomatoes")
        self.assertEqual(sr.did_you_mean("fresh tomatos", self.VOCAB), "fresh tomatoes")

    def test_nothing_to_fix(self):
        self.assertIsNone(sr.did_you_mean("tomatoes", self.VOCAB))
        self.assertIsNone(sr.did_you_mean("zzzzzz", self.VOCAB))
        self.assertIsNone(sr.did_you_mean("", self.VOCAB))
        self.assertIsNone(sr.did_you_mean("tomatos", []))


if __name__ == "__main__":
    unittest.main()
