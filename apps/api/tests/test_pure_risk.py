import unittest
from datetime import datetime, timedelta, timezone

from app.risk import rules as r

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)
H = lambda n: NOW - timedelta(hours=n)  # noqa: E731


class Payments(unittest.TestCase):
    def test_three_failures_flag_one_phone(self):
        a = [{"phone": "254712345678", "status": "failed", "at": H(i), "order_number": 10 + i} for i in (1, 2, 3)]
        a.append({"phone": "254799999999", "status": "failed", "at": H(1), "order_number": 1})
        f = r.payment_failures(a, NOW)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["count"], 3)
        self.assertNotIn("254712345678", str(f[0]))  # only the masked phone is shown

    def test_old_or_successful_attempts_do_not_count(self):
        a = [{"phone": "254712345678", "status": "failed", "at": H(30), "order_number": 1}] * 3 + [{"phone": "254712345678", "status": "succeeded", "at": H(1), "order_number": 2}] * 3
        self.assertEqual(r.payment_failures(a, NOW), [])


class Velocity(unittest.TestCase):
    def test_five_in_a_day(self):
        o = [{"phone": "254712345678", "at": H(i), "number": i} for i in range(5)]
        self.assertEqual(r.order_velocity(o, NOW)[0]["count"], 5)
        self.assertEqual(r.order_velocity(o[:4], NOW), [])


class Values(unittest.TestCase):
    HIST = [10000, 12000, 15000, 14000, 13000, 11000, 16000, 12500, 13500, 14500]

    def test_flags_only_the_outlier(self):
        f = r.unusual_values([{"number": 1, "total_minor": 15000}, {"number": 2, "total_minor": 900000}], self.HIST)
        self.assertEqual([x["evidence"]["orders"] for x in f], [[2]])

    def test_no_flag_without_history(self):
        self.assertEqual(r.unusual_values([{"number": 1, "total_minor": 9_000_000}], self.HIST[:5]), [])


class Refunds(unittest.TestCase):
    def test_pattern(self):
        self.assertEqual(len(r.refund_pattern(4, 30000, 10, 100000)), 1)

    def test_not_enough_data_or_low_share(self):
        self.assertEqual(r.refund_pattern(2, 90000, 10, 100000), [])
        self.assertEqual(r.refund_pattern(4, 5000, 10, 100000), [])
        self.assertEqual(r.refund_pattern(4, 30000, 3, 100000), [])


class Inventory(unittest.TestCase):
    def test_large_drop_repeat_and_negative(self):
        mv = [{"product": "Tomatoes", "delta": -25, "kind": "adjustment", "actor": "u1", "at": H(5)}]
        mv += [{"product": "Mangoes", "delta": -1, "kind": "adjustment", "actor": "u2", "at": H(i)} for i in range(1, 6)]
        mv.append({"product": "Old", "delta": -99, "kind": "adjustment", "actor": "u3", "at": H(24 * 30)})
        mv.append({"product": "Sale", "delta": -50, "kind": "sale", "actor": None, "at": H(1)})
        f = r.inventory_flags(mv, [{"product": "Beans", "available": -3}], NOW)
        self.assertEqual(sorted(x["rule"] for x in f), ["negative_stock", "stock_drop", "stock_repeat"])


class Reviews(unittest.TestCase):
    F = {"rule": "payment_failures", "subject_key": "k1", "title": "t", "count": 3}

    def test_dismissed_hidden_until_worse(self):
        self.assertEqual(r.apply_reviews([self.F], {"k1": {"status": "dismissed", "note": "ok", "count": 3}}), [])
        worse = r.apply_reviews([{**self.F, "count": 4}], {"k1": {"status": "dismissed", "note": "ok", "count": 3}})
        self.assertEqual(worse[0]["status"], "open")

    def test_watching_and_confirmed_stay_visible_and_sort_after_open(self):
        flags = [{**self.F, "subject_key": "a", "title": "a"}, {**self.F, "subject_key": "b", "title": "b"}, {**self.F, "subject_key": "c", "title": "c"}]
        out = r.apply_reviews(flags, {"a": {"status": "confirmed", "note": "x", "count": 3}, "b": {"status": "watching", "note": "y", "count": 3}})
        self.assertEqual([f["status"] for f in out], ["open", "watching", "confirmed"])

    def test_keys_are_stable_and_hide_the_subject(self):
        k = r.subject_key("payment_failures", "254712345678")
        self.assertEqual(k, r.subject_key("payment_failures", "254712345678"))
        self.assertNotIn("2547", k)


if __name__ == "__main__":
    unittest.main()
