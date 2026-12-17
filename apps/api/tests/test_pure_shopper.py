import unittest

from app.ai import shopper_rules as r

SHOP = [
    {"name": "Organic Tomatoes", "slug": "tomatoes", "description": "Fresh", "attributes": {}, "price_minor": 15000, "available": 10, "variants": []},
    {"name": "Running Shoes", "slug": "shoes", "description": "Light", "attributes": {}, "price_minor": 400000, "available": None, "variants": [
        {"options": {"Size": "42"}, "price_minor": 400000, "available": 3}, {"options": {"Size": "43"}, "price_minor": 450000, "available": 0}]},
    {"name": "Luxury Shoes", "slug": "lux", "description": "", "attributes": {}, "price_minor": 900000, "available": 5, "variants": []},
    {"name": "Sold Out Mangoes", "slug": "mango", "description": "", "attributes": {}, "price_minor": 5000, "available": 0, "variants": []},
]


def f(**kw):
    clean, why = r.validate_filters(kw)
    assert clean is not None, why
    return clean


class Filters(unittest.TestCase):
    def test_price_in_shillings_to_minor(self):
        c = f(keywords=["shoes"], max_price="5,000")
        self.assertEqual(c["max_price_minor"], 500000)

    def test_bad_price_refused(self):
        self.assertIsNone(r.validate_filters({"keywords": ["x"], "max_price": "cheap"})[0])
        self.assertIsNone(r.validate_filters({"keywords": ["x"], "max_price": -5})[0])
        self.assertIsNone(r.validate_filters({"keywords": ["x"], "min_price": 10, "max_price": 5})[0])

    def test_empty_search_refused(self):
        self.assertIsNone(r.validate_filters({"keywords": []})[0])
        self.assertIsNone(r.validate_filters([])[0])

    def test_html_and_caps(self):
        c = f(keywords=["<b>shoes</b>", "a", "b", "c", "d", "e", "f"])
        self.assertEqual(len(c["keywords"]), 5)
        self.assertNotIn("<", c["keywords"][0])

    def test_in_stock_default_on(self):
        self.assertTrue(f(keywords=["x"])["in_stock_only"])
        self.assertFalse(f(keywords=["x"], in_stock_only=False)["in_stock_only"])


class Matching(unittest.TestCase):
    def test_price_and_size(self):
        got = r.match(SHOP, f(keywords=["shoes"], max_price=5000, options={"size": "42"}))
        self.assertEqual([g["slug"] for g in got], ["shoes"])

    def test_out_of_stock_variant_excluded(self):
        self.assertEqual(r.match(SHOP, f(keywords=["shoes"], options={"size": "43"})), [])

    def test_out_of_stock_product_excluded_unless_asked(self):
        self.assertEqual(r.match(SHOP, f(keywords=["mangoes"])), [])
        self.assertEqual(len(r.match(SHOP, f(keywords=["mangoes"], in_stock_only=False))), 1)

    def test_price_only(self):
        got = r.match(SHOP, f(max_price=200))
        self.assertEqual([g["slug"] for g in got], ["tomatoes"])

    def test_sorted_by_relevance_then_price(self):
        got = r.match(SHOP, f(keywords=["shoes"]))
        self.assertEqual([g["slug"] for g in got], ["shoes", "lux"])

    def test_nothing_invented(self):
        self.assertEqual(r.match(SHOP, f(keywords=["laptop"])), [])


if __name__ == "__main__":
    unittest.main()
