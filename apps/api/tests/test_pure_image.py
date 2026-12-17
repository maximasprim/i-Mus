import struct
import unittest

from app.ai import image_rules as r


def png(w, h, extra=b""):
    ihdr = struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00"
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + b"\x00\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + extra + chunk(b"IDAT", b"abc") + chunk(b"IEND", b"")


def jpeg(w, h, app1=b"Exif\x00\x00GPS-SECRET"):
    def seg(m, d): return b"\xff" + bytes([m]) + struct.pack(">H", len(d) + 2) + d
    return b"\xff\xd8" + seg(0xE0, b"JFIF\x00") + seg(0xE1, app1) + seg(0xFE, b"a comment") + seg(0xC0, b"\x08" + struct.pack(">HH", h, w) + b"\x03") + b"\xff\xda\x00\x02" + b"scan-data" + b"\xff\xd9"


class Dimensions(unittest.TestCase):
    def test_png(self):
        self.assertEqual(r.dimensions(png(800, 600)), (800, 600))

    def test_jpeg(self):
        self.assertEqual(r.dimensions(jpeg(1200, 900)), (1200, 900))

    def test_gif(self):
        self.assertEqual(r.dimensions(b"GIF89a" + struct.pack("<HH", 64, 32) + b"\x00" * 10), (64, 32))

    def test_webp_variants(self):
        vp8x = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8X" + b"\x0a\x00\x00\x00" + b"\x00" * 4 + (999).to_bytes(3, "little") + (499).to_bytes(3, "little")
        self.assertEqual(r.dimensions(vp8x), (1000, 500))
        bits = (639) | (479 << 14)
        vp8l = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8L" + b"\x05\x00\x00\x00" + b"\x2f" + bits.to_bytes(4, "little")
        self.assertEqual(r.dimensions(vp8l), (640, 480))
        vp8 = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8 " + b"\x0a\x00\x00\x00" + b"\x00\x00\x00" + b"\x9d\x01\x2a" + struct.pack("<HH", 320, 240)
        self.assertEqual(r.dimensions(vp8), (320, 240))

    def test_garbage_is_none_not_a_crash(self):
        for bad in (b"", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF", b"not an image", b"\xff\xd8\xff\xe0\x00"):
            self.assertIsNone(r.dimensions(bad))


class Quality(unittest.TestCase):
    def codes(self, size, n=50_000):
        return [i["code"] for i in r.quality_issues(size, n)]

    def test_good_photo_has_no_issues(self):
        self.assertEqual(self.codes((1200, 900)), [])

    def test_resolution_tiers(self):
        self.assertEqual(self.codes((250, 250)), ["very_low_resolution"])
        self.assertEqual(self.codes((500, 500)), ["low_resolution"])

    def test_shape_and_size(self):
        self.assertIn("extreme_shape", self.codes((3000, 600)))
        self.assertIn("tiny_file", self.codes((1000, 1000), 2000))

    def test_unreadable(self):
        self.assertEqual(self.codes(None), ["unreadable"])


class Metadata(unittest.TestCase):
    def test_jpeg_exif_and_comment_removed_picture_kept(self):
        out = r.strip_metadata(jpeg(10, 10), "image/jpeg")
        self.assertNotIn(b"GPS-SECRET", out)
        self.assertNotIn(b"a comment", out)
        self.assertIn(b"scan-data", out)
        self.assertIn(b"JFIF", out)
        self.assertEqual(r.dimensions(out), (10, 10))

    def test_png_text_chunks_removed(self):
        def chunk(t, d): return struct.pack(">I", len(d)) + t + d + b"\x00\x00\x00\x00"
        data = png(10, 10, chunk(b"tEXt", b"Author\x00Jane") + chunk(b"eXIf", b"GPS-SECRET"))
        out = r.strip_metadata(data, "image/png")
        self.assertNotIn(b"GPS-SECRET", out)
        self.assertNotIn(b"Jane", out)
        self.assertEqual(r.dimensions(out), (10, 10))

    def test_other_formats_and_corrupt_files_are_never_sent(self):
        self.assertIsNone(r.strip_metadata(b"RIFF....WEBP", "image/webp"))
        self.assertIsNone(r.strip_metadata(b"\xff\xd8\xff\xe1\xff\xff", "image/jpeg"))
        self.assertIsNone(r.strip_metadata(b"\x89PNG\r\n\x1a\n\x00\x00", "image/png"))


class Suggestions(unittest.TestCase):
    VOC = {"Shoes": ["Size", "Colour"], "Fruit": ["Origin"]}

    def test_category_must_be_the_shops_own(self):
        out, _ = r.validate_suggestion({"category": "shoes", "attributes": {"colour": "Red", "Weight": "2kg"}, "description": "Red shoes."}, self.VOC)
        self.assertEqual(out["category"], "Shoes")
        self.assertEqual(out["attributes"], {"Colour": "Red"})  # Weight is not defined for Shoes

    def test_invented_category_dropped(self):
        out, _ = r.validate_suggestion({"category": "Electronics", "attributes": {"Size": "42"}, "description": "A thing."}, self.VOC)
        self.assertIsNone(out["category"])
        self.assertEqual(out["attributes"], {})

    def test_empty_is_an_error(self):
        self.assertIsNone(r.validate_suggestion({"category": "Nope"}, self.VOC)[0])
        self.assertIsNone(r.validate_suggestion([], self.VOC)[0])

    def test_text_is_cleaned(self):
        out, _ = r.validate_suggestion({"description": "<b>Nice</b> see https://evil.example", "alt_text": "A red shoe"}, self.VOC)
        self.assertNotIn("<", out["description"])
        self.assertNotIn("evil", out["description"])

    def test_fingerprint_identical_bytes_match(self):
        self.assertEqual(r.fingerprint(b"abc"), r.fingerprint(b"abc"))
        self.assertNotEqual(r.fingerprint(b"abc"), r.fingerprint(b"abd"))


if __name__ == "__main__":
    unittest.main()
