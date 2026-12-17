import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("shr2", pathlib.Path(__file__).parent.parent / "app" / "shipments" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Input(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(r.input_problems("G4S", "AB-1234/5", "https://track.g4s.example/ab"), [])
        self.assertEqual(r.input_problems("Own delivery", None, None), [])
        self.assertEqual(r.input_problems("Own delivery", "", ""), [])

    def test_bad(self):
        self.assertTrue(r.input_problems("", None, None))
        self.assertTrue(r.input_problems("   ", None, None))
        self.assertTrue(r.input_problems("G4S", "x", None))  # too short
        self.assertTrue(r.input_problems("G4S", "bad;number", None))
        for url in ("http://track.example.com", "https://localhost", "javascript:alert(1)", "https://u:p@track.example.com/", "track.example.com"):
            self.assertTrue(r.input_problems("G4S", None, url), url)

    def test_clean(self):
        self.assertEqual(r.clean("  G4S \n Kenya ", 60), "G4S Kenya")
        self.assertIsNone(r.clean("  ", 60))


class Order(unittest.TestCase):
    def test_can_ship(self):
        for ok in ("ready_for_dispatch", "dispatched", "delivered"):
            self.assertIsNone(r.can_ship(ok), ok)
        self.assertIn("not been paid", r.can_ship("pending_payment") or "")
        self.assertIn("Ready for dispatch", r.can_ship("processing") or "")
        for bad in ("cancelled", "refunded", "returned", "refund_pending"):
            self.assertIn("nothing should be shipped", r.can_ship(bad) or "", bad)

    def test_dispatch_only_from_ready(self):
        self.assertTrue(r.should_dispatch("ready_for_dispatch"))
        self.assertFalse(r.should_dispatch("dispatched"))
        self.assertFalse(r.should_dispatch("delivered"))

    def test_parcel_status_moves(self):
        self.assertIsNone(r.next_status_problem("shipped", "delivered"))
        self.assertIsNone(r.next_status_problem("shipped", "returned"))
        self.assertIsNone(r.next_status_problem("delivered", "returned"))
        self.assertIsNone(r.next_status_problem("shipped", "shipped"))
        self.assertIsNotNone(r.next_status_problem("delivered", "shipped"))
        self.assertIsNotNone(r.next_status_problem("returned", "delivered"))
        self.assertIsNotNone(r.next_status_problem("shipped", "lost"))

    def test_order_delivered_when_all_live_parcels_arrive(self):
        self.assertTrue(r.order_should_be_delivered("dispatched", ["delivered"]))
        self.assertTrue(r.order_should_be_delivered("dispatched", ["delivered", "delivered"]))
        self.assertFalse(r.order_should_be_delivered("dispatched", ["delivered", "shipped"]))
        self.assertTrue(r.order_should_be_delivered("dispatched", ["delivered", "returned"]))
        self.assertFalse(r.order_should_be_delivered("dispatched", ["returned"]))
        self.assertFalse(r.order_should_be_delivered("dispatched", []))
        self.assertFalse(r.order_should_be_delivered("ready_for_dispatch", ["delivered"]))


if __name__ == "__main__":
    unittest.main()
