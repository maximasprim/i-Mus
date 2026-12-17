import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("sr", pathlib.Path(__file__).parent.parent / "app" / "site" / "rules.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)


class PageTests(unittest.TestCase):
    def test_clean_page(self):
        clean, errs = sr.validate_page({
            "title": " <b>Features</b> ", "intro": "Everything <script>x</script>in one place",
            "sections": [{"heading": "Orders", "body": "Track them.", "bullets": ["One", " ", "Two"]}],
            "cta": {"label": "Start free", "href": "/register"},
        })
        self.assertEqual(errs, [])
        self.assertEqual(clean["title"], "Features")
        self.assertEqual(clean["intro"], "Everything xin one place")
        self.assertEqual(clean["sections"][0]["bullets"], ["One", "Two"])
        self.assertEqual(clean["cta"], {"label": "Start free", "href": "/register"})

    def test_rejections(self):
        self.assertIsNone(sr.validate_page("x")[0])
        self.assertIsNone(sr.validate_page({"title": " "})[0])
        self.assertIsNone(sr.validate_page({"title": "T", "sections": [{}]})[0])
        self.assertIsNone(sr.validate_page({"title": "T", "sections": [{"heading": "h"}] * (sr.MAX_SECTIONS + 1)})[0])
        self.assertIsNone(sr.validate_page({"title": "T", "sections": [{"bullets": ["x"] * (sr.MAX_BULLETS + 1)}]})[0])
        self.assertIsNone(sr.validate_page({"title": "T", "cta": {"label": "Go", "href": "javascript:alert(1)"}})[0])
        self.assertIsNone(sr.validate_page({"title": "T", "cta": {"label": "", "href": "/x"}})[0])

    def test_links(self):
        for ok in ("/pricing", "/register?plan=growth", "/help#faq", "https://example.com/docs"):
            self.assertEqual(sr.safe_href(ok), ok, ok)
        for bad in ("//evil.com", "javascript:alert(1)", "data:text/html,x", "http://example.com", "https://exa mple.com", "", None, "/a b", "ftp://x"):
            self.assertIsNone(sr.safe_href(bad), bad)

    def test_title_truncated_and_empty_cta_ignored(self):
        clean, _ = sr.validate_page({"title": "x" * 500, "cta": {}})
        self.assertEqual(len(clean["title"]), sr.LIMITS["title"])
        self.assertNotIn("cta", clean)


class InquiryTests(unittest.TestCase):
    GOOD = {"name": "Wanjiru K", "email": "W@Example.com", "phone": "0712 345 678", "company": "Farm Ltd", "message": "We sell vegetables and want a shop."}

    def test_good(self):
        clean, errs = sr.validate_inquiry(self.GOOD)
        self.assertEqual(errs, [])
        self.assertEqual(clean["email"], "w@example.com")

    def test_bad_fields(self):
        for field, value in (("name", "A"), ("email", "nope"), ("phone", "abc"), ("message", "short")):
            self.assertIsNone(sr.validate_inquiry({**self.GOOD, field: value})[0], field)
        clean, _ = sr.validate_inquiry({**self.GOOD, "phone": "", "company": ""})
        self.assertIsNone(clean["phone"])
        self.assertIsNone(clean["company"])


class KeyTests(unittest.TestCase):
    def test_every_page_has_a_swahili_key(self):
        for k in sr.BASE_KEYS:
            self.assertIn(k, sr.KEYS)
            self.assertIn("sw_" + k, sr.KEYS)

    def test_keys_fit_the_column(self):
        self.assertTrue(all(len(k) <= 40 for k in sr.KEYS))

    def test_unknown_key_is_not_allowed(self):
        self.assertNotIn("sw_nothing", sr.KEYS)
        self.assertNotIn("sw_sw_home", sr.KEYS)
