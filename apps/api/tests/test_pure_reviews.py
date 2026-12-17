import importlib.util
import pathlib
import unittest

_spec = importlib.util.spec_from_file_location("rvr", pathlib.Path(__file__).parent.parent / "app" / "reviews" / "rules.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)


class Validation(unittest.TestCase):
    def test_ok(self):
        self.assertIsNone(r.review_problem(5, "Great", "Fresh and sweet"))
        self.assertIsNone(r.review_problem(1, "", "Bad"))
        self.assertIsNone(r.review_problem(3, "Fine", ""))

    def test_rating(self):
        for bad in (0, 6, -1, "5", None, 4.5, True):
            self.assertIsNotNone(r.review_problem(bad, "t", "b"), bad)

    def test_text(self):
        self.assertIsNotNone(r.review_problem(5, "", ""))
        self.assertIsNotNone(r.review_problem(5, "   ", "  \n "))
        self.assertIsNotNone(r.review_problem(5, "x" * 101, "b"))
        self.assertIsNotNone(r.review_problem(5, "t", "x" * 2001))
        self.assertIsNotNone(r.review_problem(5, "t", "buy at http://spam.example"))
        self.assertIsNotNone(r.review_problem(5, "visit www.spam.example", "b"))

    def test_clean(self):
        self.assertEqual(r.clean(" a \n\n  b\x00c ", 20), "a b c")
        self.assertEqual(r.clean("a\r\n\r\n\r\n\r\nb", 20, keep_newlines=True), "a\n\nb")
        self.assertEqual(r.clean("x" * 30, 5), "xxxxx")


class Names(unittest.TestCase):
    def test_display(self):
        self.assertEqual(r.display_name("Jane Wanjiru"), "Jane W.")
        self.assertEqual(r.display_name("jane mary wanjiru"), "jane M.")
        self.assertEqual(r.display_name("Jane"), "Jane")
        self.assertEqual(r.display_name(""), "Customer")
        self.assertEqual(r.display_name(None), "Customer")


class Summary(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(r.summarize([]), {"count": 0, "average": None, "distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}})

    def test_average_and_distribution(self):
        s = r.summarize([5, 4, 4])
        self.assertEqual((s["count"], s["average"]), (3, 4.3))
        self.assertEqual(s["distribution"]["4"], 2)
        self.assertEqual(r.summarize([5, 4])["average"], 4.5)  # exact halves round up
        self.assertEqual(r.summarize([7, 0, 3])["count"], 1)  # junk is ignored


class Moderation(unittest.TestCase):
    def test_status(self):
        self.assertEqual(r.next_status(True), "published")
        self.assertEqual(r.next_status(False), "pending")
        self.assertEqual(r.decision_status("publish"), "published")
        self.assertEqual(r.decision_status("reject"), "rejected")
        self.assertIsNone(r.decision_status("delete"))

    def test_sort(self):
        self.assertEqual(r.pick_sort("highest"), "highest")
        self.assertEqual(r.pick_sort("zzz"), "newest")
        self.assertEqual(r.pick_sort(None), "newest")


if __name__ == "__main__":
    unittest.main()
