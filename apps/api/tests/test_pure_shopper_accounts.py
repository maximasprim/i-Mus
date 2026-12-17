import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("shr", pathlib.Path(__file__).parent.parent / "app" / "shoppers" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Identity(unittest.TestCase):
    def test_email(self):
        self.assertEqual(r.normalize_email("  Jane@Example.COM "), "jane@example.com")
        for bad in ("", "nope", "a@b", "a b@c.com", None):
            self.assertIsNone(r.normalize_email(bad), bad)

    def test_phone(self):
        for raw in ("0712 345 678", "+254712345678", "254712345678", "0112-345-678"):
            self.assertTrue((r.normalize_phone(raw) or "").startswith("254"), raw)
        self.assertEqual(r.normalize_phone("0712345678"), "254712345678")
        for bad in ("", "0212345678", "071234567", None):
            self.assertIsNone(r.normalize_phone(bad), bad)


class Passwords(unittest.TestCase):
    def test_rules(self):
        self.assertIsNotNone(r.password_problem("short", "a@b.co"))
        self.assertIsNotNone(r.password_problem("password123", "a@b.co"))
        self.assertIsNotNone(r.password_problem("janedoe-2024-x", "janedoe@x.co"))
        self.assertIsNotNone(r.password_problem("x" * 129, "a@b.co"))
        self.assertIsNone(r.password_problem("a long fine phrase", "janedoe@x.co"))


class Addresses(unittest.TestCase):
    GOOD = {"name": "Jane", "phone": "0712345678", "county": "Nairobi", "address_line": "Moi Ave 1"}

    def test_good_and_bad(self):
        self.assertIsNone(r.address_problem(self.GOOD))
        for key in ("name", "phone", "county", "address_line"):
            self.assertIsNotNone(r.address_problem({**self.GOOD, key: ""}), key)
        self.assertIsNotNone(r.address_problem({**self.GOOD, "phone": "123"}))

    def test_clean_and_limits(self):
        self.assertEqual(r.clean("  a \n\t b\x00c ", 10), "a b c")
        self.assertEqual(r.clean("x" * 50, 5), "xxxxx")
        self.assertTrue(r.can_add(4, r.MAX_ADDRESSES))
        self.assertFalse(r.can_add(5, r.MAX_ADDRESSES))


if __name__ == "__main__":
    unittest.main()
