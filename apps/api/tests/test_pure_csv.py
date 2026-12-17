import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("cr", pathlib.Path(__file__).parent.parent / "app" / "catalog" / "csv_rules.py")
cr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cr)


class PriceTests(unittest.TestCase):
    def test_prices(self):
        for raw, want in (("150", 15000), ("1,250.50", 125050), ("KES 99", 9900), ("Ksh. 5.5", 550), ("0", 0), ("12.30", 1230)):
            self.assertEqual(cr.parse_price(raw), want, raw)
        for bad in ("", "abc", "-5", "1.234", "1e3", "1.", ".5", "99999999999"):
            self.assertIsNone(cr.parse_price(bad), bad)


class ParseTests(unittest.TestCase):
    def test_happy_path_with_aliases_bom_and_slug_from_name(self):
        r = cr.parse("﻿Title,Price (KES),Code\nGreen Tomatoes,150,T1\nOnions,80,\n")
        self.assertIsNone(r["problem"])
        self.assertEqual(r["errors"], [])
        self.assertEqual([(x["slug"], x["price_minor"], x["sku"], x["status"]) for x in r["rows"]], [("green-tomatoes", 15000, "T1", "draft"), ("onions", 8000, None, "draft")])

    def test_semicolon_and_tab_delimiters(self):
        self.assertEqual(len(cr.parse("name;price\nA;1\nB;2")["rows"]), 2)
        self.assertEqual(len(cr.parse("name\tprice\nA\t1")["rows"]), 1)

    def test_errors_carry_spreadsheet_row_numbers_and_good_rows_survive(self):
        r = cr.parse("name,price,status\nOK,10,draft\n,5,draft\nBad,abc,draft\nWorse,5,sold\nOK2,7,published\n")
        self.assertEqual([x["name"] for x in r["rows"]], ["OK", "OK2"])
        self.assertEqual(sorted({e["row"] for e in r["errors"]}), [3, 4, 5])

    def test_duplicate_slug_in_file(self):
        r = cr.parse("name,price\nTomatoes,1\ntomatoes,2\n")
        self.assertEqual(len(r["rows"]), 1)
        self.assertEqual(r["errors"][0]["row"], 3)

    def test_missing_required_columns_and_empty_files(self):
        self.assertIn("name", cr.parse("price\n1")["problem"])
        self.assertIn("price", cr.parse("name\nA")["problem"])
        self.assertIsNotNone(cr.parse("")["problem"])
        self.assertIsNotNone(cr.parse("name,price\n")["problem"])
        self.assertIsNotNone(cr.parse("name,price,name\nA,1,B")["problem"])

    def test_limits(self):
        big = "name,price\n" + "\n".join(f"P{i},1" for i in range(cr.MAX_ROWS + 1))
        self.assertIn("At most", cr.parse(big)["problem"])
        self.assertIn("too large", cr.parse("x" * (cr.MAX_CHARS + 1))["problem"])

    def test_html_is_stripped_and_unknown_columns_reported(self):
        r = cr.parse("name,price,description,colour\n<b>Mango</b>,5,<script>x</script>Sweet,red\n")
        self.assertEqual((r["rows"][0]["name"], r["rows"][0]["description"]), ("Mango", "xSweet"))
        self.assertEqual(r["ignored_columns"], ["colour"])

    def test_our_own_formula_guard_is_undone_on_the_way_in(self):
        r = cr.parse("name,price,description\nCable,5,'-5 volts\nTea,3,'normal\n")
        self.assertEqual(r["rows"][0]["description"], "-5 volts")
        self.assertEqual(r["rows"][1]["description"], "'normal")  # only the guard we add is removed

    def test_quoted_commas_and_newlines(self):
        r = cr.parse('name,price,description\n"Salt, fine",20,"line1\nline2"\n')
        self.assertEqual((r["rows"][0]["name"], r["rows"][0]["description"]), ("Salt, fine", "line1\nline2"))

    def test_slugify(self):
        self.assertEqual(cr.slugify("  Mama's Spices & Herbs!! "), "mama-s-spices-herbs")
        self.assertEqual(cr.slugify("***"), "")


class TestBigLimits(unittest.TestCase):
    def test_row_cap_is_a_parameter(self):
        text = "name,price\n" + "".join(f"P{i},1\n" for i in range(600))
        self.assertIn("At most 500", cr.parse(text)["problem"])
        out = cr.parse(text, max_rows=cr.BIG_MAX_ROWS, max_chars=cr.BIG_MAX_CHARS)
        self.assertIsNone(out["problem"])
        self.assertEqual(len(out["rows"]), 600)

    def test_big_cap_still_applies(self):
        text = "name,price\n" + "".join(f"P{i},1\n" for i in range(cr.BIG_MAX_ROWS + 1))
        self.assertIn(f"At most {cr.BIG_MAX_ROWS}", cr.parse(text, max_rows=cr.BIG_MAX_ROWS, max_chars=cr.BIG_MAX_CHARS)["problem"])


if __name__ == "__main__":
    unittest.main()
