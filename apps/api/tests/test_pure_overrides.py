import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("ov", pathlib.Path(__file__).parent.parent / "app" / "billing" / "overrides.py")
ov = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ov)


class OverrideTests(unittest.TestCase):
    def test_valid(self):
        clean, errs = ov.validate({"features": {"marketplace": True}, "limits": {"max_products": 5, "max_staff": None}})
        self.assertEqual(errs, [])
        self.assertEqual(clean, {"features": {"marketplace": True}, "limits": {"max_products": 5, "max_staff": None}})
        self.assertEqual(ov.validate({})[0], {"features": {}, "limits": {}})

    def test_invalid(self):
        for bad in ("x", {"features": {"time_travel": True}}, {"features": {"marketplace": "yes"}}, {"limits": {"max_products": -1}},
                    {"limits": {"max_products": 1.5}}, {"limits": {"max_products": True}}, {"limits": {"nope": 1}}, {"extra": 1},
                    {"limits": {"max_staff": ov.MAX_LIMIT + 1}}, {"features": []}):
            self.assertIsNone(ov.validate(bad)[0], bad)

    def test_merge(self):
        f, l = ov.merge({"custom_domain": True}, {"max_products": 25, "max_staff": 1}, {"features": {"marketplace": True, "custom_domain": False}, "limits": {"max_products": None}})
        self.assertEqual(f, {"custom_domain": False, "marketplace": True})
        self.assertEqual(l, {"max_products": None, "max_staff": 1})

    def test_merge_without_overrides_or_with_junk(self):
        self.assertEqual(ov.merge({"a": True}, {"max_staff": 2}, None), ({"a": True}, {"max_staff": 2}))
        self.assertEqual(ov.merge({}, {}, {"features": {"bogus": True}, "limits": {"bogus": 1}}), ({}, {}))
