import unittest

from app.ai import support_rules as r

ARTS = [
    {"id": "1", "title": "Delivery times", "body": "Orders in Nairobi arrive within 2 days. Other towns take 3 to 5 days."},
    {"id": "2", "title": "Return policy", "body": "You can return unopened items within 7 days for an exchange."},
    {"id": "3", "title": "Payment methods", "body": "We accept M-Pesa only. You pay when you check out."},
]


class Retrieval(unittest.TestCase):
    def test_finds_the_right_article(self):
        got = r.retrieve("how long does delivery take to Nairobi?", ARTS)
        self.assertEqual(got[0]["id"], "1")

    def test_stemming(self):
        self.assertEqual(r.retrieve("can I return items", ARTS)[0]["id"], "2")

    def test_nothing_relevant_returns_nothing(self):
        self.assertEqual(r.retrieve("do you sell laptops", ARTS), [])
        self.assertEqual(r.retrieve("???", ARTS), [])

    def test_limited_to_top_k(self):
        arts = [{"id": str(i), "title": "delivery", "body": "delivery info"} for i in range(10)]
        self.assertEqual(len(r.retrieve("delivery", arts)), r.TOP_K)


class Sensitive(unittest.TestCase):
    def test_flags(self):
        for q, why in (("I was charged twice for my order", "payment"), ("My child is allergic, is this safe?", "safety"),
                       ("I will call the police", "complaint"), ("Where is my order?", "order_problem"), ("please delete my data", "privacy")):
            self.assertEqual(r.sensitive_reason(q), why, q)

    def test_ordinary_questions_pass(self):
        for q in ("How long does delivery take?", "Do you accept M-Pesa?", "What is your return policy"):
            self.assertIsNone(r.sensitive_reason(q), q)

    def test_whole_words_only(self):
        self.assertIsNone(r.sensitive_reason("Do you sell tissue paper"))  # "sue" inside "tissue"


class Answers(unittest.TestCase):
    SRC = "Orders in Nairobi arrive within 2 days. Other towns take 3 to 5 days."

    def test_sourced_answer_kept(self):
        a, _ = r.validate_answer({"answer": "Nairobi orders arrive within 2 days.", "can_answer": True}, self.SRC)
        self.assertEqual(a["answer"], "Nairobi orders arrive within 2 days.")

    def test_invented_promise_dropped(self):
        a, _ = r.validate_answer({"answer": "Delivery is free and guaranteed in 1 day.", "can_answer": True}, self.SRC)
        self.assertIsNone(a["answer"])
        self.assertEqual(a["reason"], "unsourced")

    def test_cannot_answer_is_respected(self):
        a, _ = r.validate_answer({"answer": "", "can_answer": False}, self.SRC)
        self.assertEqual(a, {"answer": None, "reason": "not_covered"})

    def test_bad_shape(self):
        self.assertIsNone(r.validate_answer([], self.SRC)[0])
        self.assertIsNone(r.validate_answer({"can_answer": True}, self.SRC)[0])


class Forms(unittest.TestCase):
    def test_article(self):
        self.assertIsNotNone(r.validate_article("Hours", "We open from nine to five daily.")[0])
        self.assertEqual(len(r.validate_article("", "short")[1]), 2)

    def test_request(self):
        ok, _ = r.validate_request("Wanjiru", "0712345678", "My parcel is late please help")
        self.assertEqual(ok["name"], "Wanjiru")
        self.assertEqual(len(r.validate_request("", "", "")[1]), 3)

    def test_html_stripped(self):
        a, _ = r.validate_article("<b>Hours</b>", "We open <script>x</script>from nine to five daily.")
        self.assertNotIn("<", a["title"] + a["body"])


if __name__ == "__main__":
    unittest.main()
