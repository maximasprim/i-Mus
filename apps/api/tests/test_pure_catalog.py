"""Standard-library tests for catalog/images.py and catalog/tree.py."""
import importlib.util
import pathlib
import unittest

base = pathlib.Path(__file__).parent.parent / "app" / "catalog"


def load(name):
    spec = importlib.util.spec_from_file_location(name, base / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


images, tree = load("images"), load("tree")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
JPG = b"\xff\xd8\xff\xe0" + b"0" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 10
GIF = b"GIF89a" + b"0" * 10


class Images(unittest.TestCase):
    def test_types_come_from_the_bytes(self):
        self.assertEqual([images.sniff_image(x) for x in (PNG, JPG, WEBP, GIF)], ["image/png", "image/jpeg", "image/webp", "image/gif"])

    def test_not_images(self):
        for bad in (b"", b"<svg onload=alert(1)>", b"<html>", b"%PDF-1.7", b"MZ\x90\x00", b"RIFF\x00\x00\x00\x00WAVE"):
            self.assertIsNone(images.sniff_image(bad), bad)

    def test_upload_problems(self):
        self.assertIsNone(images.upload_problem(PNG, 0))
        self.assertIn("empty", images.upload_problem(b"", 0))
        self.assertIn("MB", images.upload_problem(PNG + b"0" * images.MAX_BYTES, 0))
        self.assertIn("Only", images.upload_problem(b"hello", 0))
        self.assertIn("at most", images.upload_problem(PNG, images.MAX_PER_PRODUCT))
        self.assertIsNone(images.upload_problem(PNG, images.MAX_PER_PRODUCT - 1))

    def test_alt_text(self):
        self.assertEqual(images.clean_alt("  red \n  tomatoes "), "red tomatoes")
        self.assertEqual(images.clean_alt(None), "")
        self.assertEqual(len(images.clean_alt("x" * 500)), 200)


class Tree(unittest.TestCase):
    P = {"a": None, "b": "a", "c": "b", "d": None}

    def test_ancestors(self):
        self.assertEqual(tree.ancestors(self.P, "c"), ["b", "a"])
        self.assertEqual(tree.ancestors(self.P, "a"), [])

    def test_ancestors_survive_a_loop_in_bad_data(self):
        self.assertEqual(tree.ancestors({"x": "y", "y": "x"}, "x"), ["y"])

    def test_moves(self):
        self.assertIsNone(tree.move_problem(self.P, "d", "a"))
        self.assertIsNone(tree.move_problem(self.P, "c", None))
        self.assertIn("own parent", tree.move_problem(self.P, "a", "a"))
        self.assertIn("sub-categories", tree.move_problem(self.P, "a", "c"))
        self.assertIn("not found", tree.move_problem(self.P, "a", "zzz"))

    def test_depth_limit(self):
        chain = {"n0": None, "n1": "n0", "n2": "n1", "n3": "n2", "solo": None, "tall": None, "tall2": "tall"}
        self.assertIn("deep", tree.move_problem(chain, "solo", "n3"))
        self.assertIn("deep", tree.move_problem(chain, "tall", "n3"))
        self.assertIsNone(tree.move_problem(chain, "solo", "n2"))


if __name__ == "__main__":
    unittest.main()
