import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("mr", pathlib.Path(__file__).parent.parent / "app" / "marketplace" / "rules.py")
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)

GOOD = {"name": "Mama Njeri Spices", "slug": "mama-njeri", "contact_email": "Njeri@Example.com", "contact_phone": "0712 345 678", "description": "<b>Spices</b> from Nyeri"}


class VendorRuleTests(unittest.TestCase):
    def test_transitions(self):
        self.assertTrue(mr.can_transition("applied", "approved"))
        self.assertTrue(mr.can_transition("applied", "rejected"))
        self.assertTrue(mr.can_transition("approved", "suspended"))
        self.assertTrue(mr.can_transition("suspended", "approved"))
        self.assertFalse(mr.can_transition("rejected", "approved"))
        self.assertFalse(mr.can_transition("applied", "suspended"))
        self.assertFalse(mr.can_transition("approved", "applied"))
        self.assertFalse(mr.can_transition("nonsense", "approved"))

    def test_commission_bounds(self):
        for ok in (0, 1000, 5000):
            self.assertIsNone(mr.commission_problem(ok), ok)
        for bad in (-1, 5001, 100000, 10.5, "10", None, True):
            self.assertIsNotNone(mr.commission_problem(bad), bad)

    def test_commission_amount_rounds_half_up(self):
        self.assertEqual(mr.commission_minor(10000, 1000), 1000)
        self.assertEqual(mr.commission_minor(15050, 1000), 1505)
        self.assertEqual(mr.commission_minor(1, 5000), 1)  # 0.5 rounds up
        self.assertEqual(mr.commission_minor(0, 1000), 0)
        self.assertEqual(mr.commission_minor(999, 0), 0)

    def test_application_is_cleaned(self):
        clean, errs = mr.validate_application(GOOD)
        self.assertEqual(errs, [])
        self.assertEqual(clean["contact_email"], "njeri@example.com")
        self.assertEqual(clean["contact_phone"], "0712345678")
        self.assertEqual(clean["description"], "Spices from Nyeri")

    def test_application_errors(self):
        for field, value in (("name", " "), ("slug", "A"), ("slug", "bad slug"), ("contact_email", "nope"), ("contact_phone", "123")):
            clean, errs = mr.validate_application({**GOOD, field: value})
            self.assertIsNone(clean, (field, value))
            self.assertTrue(errs)
        clean, _ = mr.validate_application({**GOOD, "contact_phone": ""})
        self.assertIsNone(clean["contact_phone"])
