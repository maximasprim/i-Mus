import unittest

from app.storefront import pages_rules


class PagesRules(unittest.TestCase):
    def test_unknown_key(self):
        self.assertIsNotNone(pages_rules.validate("admin", {"title": "x"})[1])
        self.assertIsNone(pages_rules.validate("admin", {"title": "x"})[0])

    def test_clean_page_strips_html(self):
        c, e = pages_rules.validate("about", {"title": "<b>Us</b>", "sections": [{"heading": "Hi", "body": "<script>x</script>We sell"}]})
        self.assertEqual(e, [])
        self.assertEqual(c["title"], "Us")
        self.assertNotIn("<", c["sections"][0]["body"])

    def test_needs_title(self):
        self.assertIsNone(pages_rules.validate("returns", {"title": " ", "sections": []})[0])


if __name__ == "__main__":
    unittest.main()
