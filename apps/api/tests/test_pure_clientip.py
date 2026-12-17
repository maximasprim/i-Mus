import unittest

from app.core.clientip import pick_client_ip as pick


class ClientIp(unittest.TestCase):
    def test_header_ignored_when_no_proxy_is_trusted(self):
        self.assertEqual(pick("6.6.6.6", "10.0.0.5", 0), "10.0.0.5")  # a visitor cannot choose their own address

    def test_one_trusted_proxy_takes_the_last_entry(self):
        self.assertEqual(pick("203.0.113.9", "10.0.0.5", 1), "203.0.113.9")
        self.assertEqual(pick("6.6.6.6, 203.0.113.9", "10.0.0.5", 1), "203.0.113.9")  # spoofed prefix is ignored

    def test_two_trusted_proxies(self):
        self.assertEqual(pick("203.0.113.9, 10.1.1.1", "10.0.0.5", 2), "203.0.113.9")

    def test_short_or_missing_header_falls_back_to_peer(self):
        self.assertEqual(pick("203.0.113.9", "10.0.0.5", 2), "10.0.0.5")
        self.assertEqual(pick(None, "10.0.0.5", 1), "10.0.0.5")
        self.assertEqual(pick("", None, 1), "unknown")

    def test_whitespace_and_length_are_handled(self):
        self.assertEqual(pick(" 203.0.113.9 ,  10.1.1.1 ", "x", 2), "203.0.113.9")
        self.assertLessEqual(len(pick("a" * 500, "x", 1)), 64)


if __name__ == "__main__":
    unittest.main()
