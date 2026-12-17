import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("ppr", pathlib.Path(__file__).parent.parent / "app" / "catalog" / "product_rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Barcodes(unittest.TestCase):
    def test_real_gtins(self):
        for good in ("4006381333931", "036000291452", "96385074", "00012345678905"):
            self.assertTrue(r.gtin_valid(good), good)
            self.assertIsNone(r.barcode_problem(good), good)

    def test_wrong_check_digit(self):
        for bad in ("4006381333932", "036000291453", "96385075"):
            self.assertFalse(r.gtin_valid(bad), bad)
            self.assertIsNotNone(r.barcode_problem(bad), bad)

    def test_own_codes(self):
        for ok in ("", None, "ABC-123", "shelf.7_a", "12345"):  # 5 digits is not a standard length, so it is just a code
            self.assertIsNone(r.barcode_problem(ok), ok)
        for bad in ("ab", "has space", "x" * 33, "-lead", "semi;colon"):
            self.assertIsNotNone(r.barcode_problem(bad), bad)

    def test_clean(self):
        self.assertEqual(r.clean_barcode(" abc-1 "), "ABC-1")
        self.assertIsNone(r.clean_barcode("  "))
        self.assertIsNone(r.clean_barcode(None))


class Prices(unittest.TestCase):
    def test_compare_at_must_be_higher(self):
        self.assertEqual(r.pricing_problems(1000, None, None), [])
        self.assertEqual(r.pricing_problems(1000, 1500, 600), [])
        self.assertTrue(r.pricing_problems(1000, 1000, None))
        self.assertTrue(r.pricing_problems(1000, 900, None))
        self.assertTrue(r.pricing_problems(1000, None, -1))
        self.assertTrue(r.pricing_problems(1000, r.MAX_MONEY + 1, None))

    def test_cost_may_exceed_price(self):
        self.assertEqual(r.pricing_problems(1000, None, 1200), [])  # a loss-making product is allowed; the margin screen shows it

    def test_margin(self):
        self.assertEqual(r.margin(1000, 600), {"margin_minor": 400, "margin_percent": 40.0, "markup_percent": 66.7})
        self.assertEqual(r.margin(1000, 1200)["margin_percent"], -20.0)
        self.assertEqual(r.margin(1000, 0), {"margin_minor": 1000, "margin_percent": 100.0, "markup_percent": None})
        self.assertIsNone(r.margin(1000, None))
        self.assertIsNone(r.margin(0, 100))

    def test_discount_percent(self):
        self.assertEqual(r.discount_percent(750, 1000), 25)
        self.assertEqual(r.discount_percent(999, 1000), None)  # under 1%
        self.assertIsNone(r.discount_percent(1000, 1000))
        self.assertIsNone(r.discount_percent(1000, 900))
        self.assertIsNone(r.discount_percent(1000, None))


class Sizes(unittest.TestCase):
    def test_ok_and_bad(self):
        self.assertEqual(r.size_problems(None, None, None, None), [])
        self.assertEqual(r.size_problems(500, 100, 200, 300), [])
        self.assertEqual(r.size_problems(500, None, None, None), [])
        self.assertTrue(r.size_problems(0, None, None, None))
        self.assertTrue(r.size_problems(-5, None, None, None))
        self.assertTrue(r.size_problems(None, 100, None, None))  # all three or none
        self.assertTrue(r.size_problems(None, 100, 0, 5))

    def test_volume(self):
        self.assertEqual(r.volume_cm3(100, 200, 300), 6000.0)
        self.assertIsNone(r.volume_cm3(100, None, 300))

    def test_text(self):
        self.assertEqual(r.clean_text("  Acme \n Foods ", 80), "Acme Foods")
        self.assertIsNone(r.clean_text("   ", 80))
        self.assertEqual(len(r.clean_text("x" * 200, 80) or ""), 80)


if __name__ == "__main__":
    unittest.main()
