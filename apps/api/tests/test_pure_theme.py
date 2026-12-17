import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.storefront import theme_rules as t  # noqa: E402


class Theme(unittest.TestCase):
    def test_contrast_known_values(self):
        self.assertAlmostEqual(t.contrast_with_white("#000000"), 21.0, places=1)
        self.assertAlmostEqual(t.contrast_with_white("#ffffff"), 1.0, places=1)
        self.assertGreater(t.contrast_with_white("#14532d"), 7)

    def test_defaults_when_empty(self):
        out, probs = t.validate({})
        self.assertEqual(probs, [])
        self.assertEqual(out, t.DEFAULTS)

    def test_valid_theme(self):
        out, probs = t.validate({"preset": "modern", "accent": "#1D4ED8", "grid_columns": 4, "title": "  Mama   Mboga ", "tagline": "Fresh"})
        self.assertEqual(probs, [])
        self.assertEqual((out["preset"], out["accent"], out["grid_columns"], out["title"]), ("modern", "#1d4ed8", 4, "Mama Mboga"))

    def test_rejections(self):
        for bad in (
            {"preset": "neon"}, {"accent": "red"}, {"accent": "#fff"}, {"accent": "#ffff00"}, {"accent": "#fefefe"},
            {"grid_columns": 5}, {"grid_columns": True}, {"title": "x" * 61}, {"announcement": 5}, {"css": "body{}"}, {"footer": "x" * 301},
        ):
            out, probs = t.validate(bad)
            self.assertIsNone(out, bad)
            self.assertTrue(probs, bad)

    def test_non_dict(self):
        self.assertIsNone(t.validate([])[0])

    def test_markup_is_kept_as_plain_text(self):
        out, _ = t.validate({"title": "<script>alert(1)</script>"})
        self.assertEqual(out["title"], "<script>alert(1)</script>")  # stored as text; the page escapes it

    def test_resolve_falls_back(self):
        self.assertEqual(t.resolve(None), t.DEFAULTS)
        r = t.resolve({"accent": "#ffff00", "preset": "earthy", "junk": 1})
        self.assertEqual((r["accent"], r["preset"]), (t.DEFAULTS["accent"], "earthy"))


if __name__ == "__main__":
    unittest.main()
