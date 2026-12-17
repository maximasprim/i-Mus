import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("whr", pathlib.Path(__file__).parent.parent / "app" / "webhooks" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Urls(unittest.TestCase):
    def test_good(self):
        self.assertIsNone(r.url_problem("https://hooks.example.com/orders?k=1"))
        self.assertIsNone(r.url_problem("https://8.8.8.8/x"))
        self.assertIsNone(r.url_problem("http://hooks.example.com/x", allow_http=True))

    def test_refused(self):
        for bad in ("", None, "ftp://x.example.com", "http://hooks.example.com", "https://localhost/", "https://127.0.0.1/", "https://10.1.2.3/", "https://192.168.0.1/",
                    "https://169.254.169.254/latest/meta-data", "https://[::1]/", "https://[fd00::1]/", "https://user:pw@example.com/", "https://example.com/#x",
                    "https://intranet/", "https://printer.local/", "https://example.com:5432/", "https://" + "a" * 600 + ".com", "https://exa mple.com/"):
            self.assertIsNotNone(r.url_problem(bad), bad)

    def test_public_ips(self):
        self.assertTrue(r.ip_is_public("8.8.8.8"))
        for ip in ("127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "::ffff:10.0.0.1", "224.0.0.1", "nonsense"):
            self.assertFalse(r.ip_is_public(ip), ip)


class Events(unittest.TestCase):
    def test_validate(self):
        self.assertIsNone(r.events_problem(["order.paid"]))
        for bad in ([], None, "order.paid", ["nope"], ["order.paid", "nope"]):
            self.assertIsNotNone(r.events_problem(bad), bad)

    def test_normalize(self):
        self.assertEqual(r.normalize_events(["review.submitted", "order.created", "order.created"]), ["order.created", "review.submitted"])


class Signing(unittest.TestCase):
    BODY = r.serialize({"b": 1, "a": "é"})

    def test_body_is_stable(self):
        self.assertEqual(self.BODY, '{"a":"é","b":1}'.encode())

    def test_roundtrip(self):
        h = r.signature_header("whsec_x", 1_700_000_000, self.BODY)
        self.assertTrue(r.verify_header("whsec_x", h, self.BODY, 1_700_000_100))

    def test_rejects(self):
        h = r.signature_header("whsec_x", 1_700_000_000, self.BODY)
        self.assertFalse(r.verify_header("whsec_y", h, self.BODY, 1_700_000_100))  # wrong secret
        self.assertFalse(r.verify_header("whsec_x", h, self.BODY + b" ", 1_700_000_100))  # body changed
        self.assertFalse(r.verify_header("whsec_x", h, self.BODY, 1_700_001_000))  # too old (replay)
        for junk in ("", "t=abc,v1=zz", "v1=abc", "garbage"):
            self.assertFalse(r.verify_header("whsec_x", junk, self.BODY, 1_700_000_000), junk)


class Retrying(unittest.TestCase):
    def test_success_and_retry_classes(self):
        self.assertTrue(r.is_success(200) and r.is_success(204))
        self.assertFalse(r.is_success(301) or r.is_success(None) or r.is_success(500))
        for code in (None, 408, 429, 500, 502, 503):
            self.assertTrue(r.should_retry(code), code)
        for code in (400, 401, 403, 404, 410, 422):
            self.assertFalse(r.should_retry(code), code)

    def test_backoff(self):
        self.assertEqual([int(r.backoff(n).total_seconds() // 60) for n in (1, 2, 3, 4)], [1, 2, 4, 8])
        self.assertEqual(int(r.backoff(20).total_seconds() // 60), 360)


if __name__ == "__main__":
    unittest.main()
