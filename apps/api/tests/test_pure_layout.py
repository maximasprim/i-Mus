import unittest

from app.storefront import layout_rules as r
from app.storefront import templates, theme_rules


class Layout(unittest.TestCase):
    def test_every_template_passes_the_same_rules_as_hand_made_settings(self):
        for key, t in templates.TEMPLATES.items():
            theme, tp = theme_rules.validate(t["theme"])
            self.assertEqual(tp, [], key)
            layout, lp = r.validate(t["layout"])
            self.assertEqual(lp, [], key)
            self.assertIsNotNone(theme)
            self.assertIsNotNone(layout)

    def test_empty_layout_is_valid_and_unknown_keys_refused(self):
        self.assertEqual(r.validate({})[1], [])
        self.assertIsNone(r.validate({"css": "body{}"})[0])
        self.assertIsNone(r.validate("x")[0])

    def test_links_must_be_safe(self):
        for bad in ("javascript:alert(1)", "//evil.example", "http://plain.example", "data:text/html,x"):
            self.assertIsNone(r.validate({"nav": [{"label": "x", "href": bad}]})[0], bad)
        ok, _ = r.validate({"nav": [{"label": "Docs", "href": "https://example.com/a"}], "footer_links": [{"label": "About", "href": "/pages/about"}]})
        self.assertEqual(len(ok["nav"]) + len(ok["footer_links"]), 2)

    def test_html_is_stripped_and_limits_apply(self):
        ok, _ = r.validate({"hero": {"headline": "<b>Big</b> sale", "button_label": "Go", "button_href": "/"}})
        self.assertEqual(ok["hero"]["headline"], "Big sale")
        self.assertIsNone(r.validate({"hero": {"headline": "x" * 81}})[0])
        self.assertIsNone(r.validate({"hero": {"headline": "ok", "button_label": "Go"}})[0])  # button without a link

    def test_featured_products(self):
        ok, _ = r.validate({"sections": [{"type": "featured_products", "title": "Picks", "product_slugs": ["a-b", "c", "a-b"]}]})
        self.assertEqual(ok["sections"][0]["product_slugs"], ["a-b", "c"])
        self.assertIsNone(r.validate({"sections": [{"type": "featured_products", "product_slugs": []}]})[0])
        self.assertIsNone(r.validate({"sections": [{"type": "featured_products", "product_slugs": ["Bad Slug"]}]})[0])
        self.assertIsNone(r.validate({"sections": [{"type": "featured_products", "product_slugs": [f"p{i}" for i in range(13)]}]})[0])

    def test_section_and_menu_caps(self):
        self.assertIsNone(r.validate({"sections": [{"type": "all_products"}] * 9})[0])
        self.assertIsNone(r.validate({"nav": [{"label": "a", "href": "/"}] * 7})[0])
        self.assertIsNone(r.validate({"sections": [{"type": "script", "src": "x"}]})[0])

    def test_image_rules(self):
        self.assertIsNone(r.image_problem("favicon", b"x" * 10, "image/png"))
        self.assertIsNotNone(r.image_problem("favicon", b"x" * (256 * 1024 + 1), "image/png"))
        self.assertIsNotNone(r.image_problem("hero", b"abc", None))
        self.assertIsNotNone(r.image_problem("avatar", b"abc", "image/png"))
        self.assertIsNotNone(r.image_problem("social", b"", "image/png"))


if __name__ == "__main__":
    unittest.main()
