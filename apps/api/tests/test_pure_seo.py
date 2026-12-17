import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("seo", pathlib.Path(__file__).parent.parent / "app" / "catalog" / "seo_rules.py")
seo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seo)


class SeoTests(unittest.TestCase):
    def test_title_and_description(self):
        self.assertEqual(seo.clean_title("  <b>Fresh</b>   tomatoes "), "Fresh tomatoes")
        self.assertEqual(len(seo.clean_title("x" * 200)), seo.TITLE_MAX)
        self.assertIsNone(seo.clean_title("   "))
        self.assertIsNone(seo.clean_description(None))
        self.assertEqual(len(seo.clean_description("y" * 500)), seo.DESC_MAX)

    def test_lists_are_cleaned_deduplicated_and_capped(self):
        self.assertEqual(seo.clean_tags(["Fresh", "fresh", " ", "<i>Farm</i>", "Veg"]), ["Fresh", "Farm", "Veg"])
        self.assertEqual(seo.clean_tags("a, b ,A,,c"), ["a", "b", "c"])
        self.assertEqual(len(seo.clean_tags([f"t{i}" for i in range(50)])), seo.TAGS_MAX)
        self.assertEqual(len(seo.clean_keywords([f"k{i}" for i in range(50)])), seo.KEYWORDS_MAX)
        self.assertEqual(len(seo.clean_tags(["z" * 100])[0]), seo.TAG_LEN)
        self.assertEqual(seo.clean_tags(None), [])
        self.assertEqual(seo.clean_tags({"a": 1}), [])

    def test_page_fallbacks(self):
        self.assertEqual(seo.page_title(None, "Tomatoes"), "Tomatoes")
        self.assertEqual(seo.page_title("Buy tomatoes", "Tomatoes"), "Buy tomatoes")
        self.assertEqual(seo.page_description(None, "<p>Ripe   and sweet</p>"), "Ripe and sweet")
        self.assertEqual(seo.page_description("Short", "Long text"), "Short")
