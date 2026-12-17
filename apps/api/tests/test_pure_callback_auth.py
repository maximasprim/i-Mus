import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("ca", pathlib.Path(__file__).parent.parent / "app" / "payments" / "callback_auth.py")
ca = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ca)


class CallbackAuthTests(unittest.TestCase):
    def test_secret_is_per_shop_and_stable(self):
        a, b = ca.tenant_secret("m", "tenant-a"), ca.tenant_secret("m", "tenant-b")
        self.assertNotEqual(a, b)
        self.assertEqual(a, ca.tenant_secret("m", "tenant-a"))
        self.assertNotEqual(a, ca.tenant_secret("other", "tenant-a"))

    def test_secret_ok(self):
        s = ca.tenant_secret("m", "t1")
        self.assertTrue(ca.secret_ok("m", "t1", s))
        self.assertFalse(ca.secret_ok("m", "t2", s))
        self.assertFalse(ca.secret_ok("m", "t1", "m"))
        self.assertFalse(ca.secret_ok("", "t1", s))
        self.assertFalse(ca.secret_ok("m", "t1", ""))

    def test_ip_allowlist(self):
        self.assertTrue(ca.ip_allowed("1.2.3.4", ""))
        self.assertTrue(ca.ip_allowed("196.201.214.5", "196.201.214.0/24, 10.0.0.1"))
        self.assertTrue(ca.ip_allowed("10.0.0.1", "196.201.214.0/24, 10.0.0.1"))
        self.assertFalse(ca.ip_allowed("8.8.8.8", "196.201.214.0/24"))
        self.assertFalse(ca.ip_allowed("unknown", "196.201.214.0/24"))
        self.assertTrue(ca.ip_allowed("10.0.0.1", "garbage, 10.0.0.1"))
        self.assertFalse(ca.ip_allowed("8.8.8.8", "garbage"))
