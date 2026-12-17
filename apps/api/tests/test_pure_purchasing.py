import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.purchasing import rules as r  # noqa: E402


def ln(pid="p", vid=None, q=5, c=1000):
    return {"product_id": pid, "variant_id": vid, "quantity": q, "unit_cost_minor": c}


class Purchasing(unittest.TestCase):
    def test_transitions(self):
        self.assertIsNone(r.can_transition("draft", "ordered"))
        self.assertIsNone(r.can_transition("draft", "cancelled"))
        self.assertIsNone(r.can_transition("ordered", "cancelled"))
        self.assertIsNone(r.can_transition("partially_received", "closed"))
        for cur, to in (("draft", "received"), ("ordered", "draft"), ("received", "cancelled"), ("partially_received", "cancelled"), ("cancelled", "ordered"), ("draft", "bogus")):
            self.assertIsNotNone(r.can_transition(cur, to), (cur, to))

    def test_line_rules(self):
        self.assertIsNone(r.line_problem(1, 0))
        for q, c in ((0, 10), (-1, 10), (1.5, 10), (True, 10), (1, -1), (1, "5"), (r.MAX_QTY + 1, 1)):
            self.assertIsNotNone(r.line_problem(q, c), (q, c))

    def test_lines_problem(self):
        self.assertIsNone(r.lines_problem([ln("a"), ln("b"), ln("a", "v1")]))
        self.assertIsNotNone(r.lines_problem([]))
        self.assertIsNotNone(r.lines_problem([ln("a"), ln("a")]))
        self.assertIsNotNone(r.lines_problem([ln("a", q=0)]))
        self.assertIsNotNone(r.lines_problem([ln(str(i)) for i in range(101)]))

    def test_total(self):
        self.assertEqual(r.total_cost([ln(q=3, c=1500), ln("b", q=2, c=250)]), 5000)

    def test_receiving(self):
        self.assertIsNone(r.receive_problem(10, 4, 6))
        self.assertIn("Only 2 more units", r.receive_problem(10, 8, 5))
        self.assertIn("Only 1 more unit is", r.receive_problem(10, 9, 5))
        for bad in (0, -1, 1.5, True, "2"):
            self.assertIsNotNone(r.receive_problem(10, 0, bad), bad)

    def test_status_after_receipt(self):
        self.assertEqual(r.status_after_receipt([{"quantity": 5, "received": 5}, {"quantity": 2, "received": 2}]), "received")
        self.assertEqual(r.status_after_receipt([{"quantity": 5, "received": 5}, {"quantity": 2, "received": 1}]), "partially_received")

    def test_can_receive_and_edit(self):
        self.assertIsNone(r.can_receive("ordered"))
        self.assertIsNone(r.can_receive("partially_received"))
        self.assertIn("ordered", r.can_receive("draft"))
        self.assertIsNotNone(r.can_receive("received"))
        self.assertTrue(r.can_edit("draft"))
        self.assertFalse(r.can_edit("ordered"))


if __name__ == "__main__":
    unittest.main()
