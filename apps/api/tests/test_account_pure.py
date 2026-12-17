"""Standard-library tests for app/iam/account.py."""
import importlib.util
import pathlib
import unittest
from datetime import datetime, timedelta, timezone

_spec = importlib.util.spec_from_file_location("account", pathlib.Path(__file__).parent.parent / "app" / "iam" / "account.py")
account = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(account)


class Tokens(unittest.TestCase):
    def test_hash_matches_and_plain_is_not_the_hash(self):
        plain, h = account.new_token()
        self.assertNotEqual(plain, h)
        self.assertTrue(account.hashes_equal(account.hash_token(plain), h))
        self.assertFalse(account.hashes_equal(account.hash_token(plain + "x"), h))

    def test_tokens_are_unique_and_long(self):
        seen = {account.new_token()[0] for _ in range(200)}
        self.assertEqual(len(seen), 200)
        self.assertGreaterEqual(min(len(t) for t in seen), 40)

    def test_expiry(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertFalse(account.is_expired(now + timedelta(seconds=1), now))
        self.assertTrue(account.is_expired(now, now))
        self.assertTrue(account.is_expired(now - timedelta(seconds=1), now))

    def test_expiry_with_naive_database_value(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertTrue(account.is_expired(datetime(2025, 12, 31), now))
        self.assertFalse(account.is_expired(datetime(2026, 1, 2), now))

    def test_ttls(self):
        self.assertEqual(account.RESET_TTL, timedelta(hours=1))
        self.assertGreater(account.VERIFY_TTL, account.RESET_TTL)


class Sessions(unittest.TestCase):
    def test_same_version_is_fresh(self):
        self.assertFalse(account.session_is_stale(3, 3))

    def test_bumped_version_is_stale(self):
        self.assertTrue(account.session_is_stale(3, 4))

    def test_token_without_version_matches_only_version_zero(self):
        self.assertFalse(account.session_is_stale(None, 0))
        self.assertTrue(account.session_is_stale(None, 1))


class Passwords(unittest.TestCase):
    def test_good(self):
        self.assertIsNone(account.password_problem("correct-horse-battery", "wanjiku@example.com"))

    def test_short(self):
        self.assertIn("10", account.password_problem("short", "a@b.co"))

    def test_common(self):
        self.assertIn("common", account.password_problem("Password123", "a@b.co"))

    def test_contains_email_name(self):
        self.assertIn("email", account.password_problem("my-wanjiku4-pass", "wanjiku4@example.com"))

    def test_short_email_names_are_not_policed(self):
        self.assertIsNone(account.password_problem("correct-horse-battery", "al@example.com"))

    def test_no_variety(self):
        self.assertIn("varied", account.password_problem("aaaaaaaaaaaa", "x@y.zz"))

    def test_too_long(self):
        self.assertIn("128", account.password_problem("a1b2" * 40, "x@y.zz"))


if __name__ == "__main__":
    unittest.main()
