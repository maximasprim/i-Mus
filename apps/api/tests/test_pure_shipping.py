"""Standard-library tests for shipping/rules.py."""
import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("rules", pathlib.Path(__file__).parent.parent / "app" / "shipping" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)

Z = [
    {"id": "1", "name": "Nairobi", "counties": ["Nairobi"], "fee_minor": 20000, "free_over_minor": 500000, "is_active": True, "position": 0},
    {"id": "2", "name": "Rest", "counties": ["Kiambu", "Nakuru"], "fee_minor": 40000, "free_over_minor": None, "is_active": True, "position": 1},
    {"id": "3", "name": "Old", "counties": ["Mombasa"], "fee_minor": 90000, "free_over_minor": None, "is_active": False, "position": 2},
]


class Counties(unittest.TestCase):
    def test_there_are_47(self):
        self.assertEqual(len(r.KENYA_COUNTIES), 47)
        self.assertEqual(len(set(r.KENYA_COUNTIES)), 47)

    def test_normalising_what_people_type(self):
        for typed, canon in (("nairobi", "Nairobi"), ("  NAKURU ", "Nakuru"), ("Murang'a", "Murang'a"), ("muranga", "Murang'a"),
                             ("Taita Taveta", "Taita-Taveta"), ("trans-nzoia", "Trans Nzoia"), ("homa bay", "Homa Bay"), ("Elgeyo Marakwet", "Elgeyo-Marakwet")):
            self.assertEqual(r.normalize_county(typed), canon, typed)

    def test_not_a_county(self):
        for bad in (None, "", "Kampala", "Westlands", "Nairobi County Road"):
            self.assertIsNone(r.normalize_county(bad), bad)

    def test_problems(self):
        self.assertIsNone(r.counties_problem(["Nairobi", "Kiambu"]))
        self.assertIn("at least one", r.counties_problem([]))
        self.assertIn("Kampala", r.counties_problem(["Nairobi", "Kampala"]))
        self.assertIn("twice", r.counties_problem(["Nairobi", "nairobi"]))


class Matching(unittest.TestCase):
    def test_match_by_county(self):
        self.assertEqual(r.match_zone(Z, "kiambu")["id"], "2")
        self.assertEqual(r.match_zone(Z, "Nairobi")["id"], "1")

    def test_inactive_zone_does_not_match(self):
        self.assertIsNone(r.match_zone(Z, "Mombasa"))

    def test_unserved_or_unknown(self):
        self.assertIsNone(r.match_zone(Z, "Kisumu"))
        self.assertIsNone(r.match_zone(Z, "Nowhere"))
        self.assertIsNone(r.match_zone(Z, None))
        self.assertIsNone(r.match_zone([], "Nairobi"))

    def test_fees_and_free_threshold(self):
        self.assertEqual(r.fee_for(Z[0], 499999), 20000)
        self.assertEqual(r.fee_for(Z[0], 500000), 0)
        self.assertEqual(r.fee_for(Z[1], 10**9), 40000)

    def test_overlap(self):
        self.assertEqual(r.overlap(Z, ["Nairobi", "Kisumu"]), ["Nairobi"])
        self.assertEqual(r.overlap(Z, ["Nairobi"], ignore_id="1"), [])
        self.assertEqual(r.overlap(Z, ["Mombasa"]), [])  # inactive zones do not block


if __name__ == "__main__":
    unittest.main()
