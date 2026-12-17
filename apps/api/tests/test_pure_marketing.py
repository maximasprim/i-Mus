import unittest

from app.ai import marketing_rules as m

FACTS = "Offer: 10% off with code KARIBU\nTomatoes: KES 150\nMangoes: KES 90\nToday: 2026-10-20"
NAMES = ["Tomatoes", "Mangoes"]


def v(kind, drafts, facts=FACTS, names=NAMES):
    return m.validate_drafts({"drafts": drafts}, kind, facts, names)


class Claims(unittest.TestCase):
    def test_sourced_numbers_pass(self):
        self.assertEqual(m.unsourced_claims("Get 10% off tomatoes at KES 150", FACTS), [])

    def test_invented_percent_money_and_big_numbers(self):
        self.assertIn("20%", m.unsourced_claims("Save 20% today", FACTS))
        self.assertIn("KES 99", m.unsourced_claims("Only KES 99!", FACTS))
        self.assertIn("5000", m.unsourced_claims("Win 5000 shillings", FACTS))

    def test_promise_words_need_the_shop_to_have_said_them(self):
        self.assertIn("free", m.unsourced_claims("Free delivery on all orders", FACTS))
        self.assertIn("organic", m.unsourced_claims("Fresh organic tomatoes", FACTS))
        self.assertEqual(m.unsourced_claims("Free delivery", FACTS + "\nFree delivery over KES 2000"), [])

    def test_word_boundaries(self):
        self.assertEqual(m.unsourced_claims("A carefree weekend", FACTS), [])


class Drafts(unittest.TestCase):
    def test_overclaiming_drafts_removed_others_kept(self):
        out, why = v("social_captions", [{"title": "A", "body": "Fresh tomatoes, 10% off with code KARIBU"}, {"title": "B", "body": "Everything free!"}])
        self.assertIsNone(why)
        self.assertEqual(len(out["drafts"]), 1)
        self.assertEqual(out["removed"], 1)

    def test_nothing_left_is_refused(self):
        self.assertIsNone(v("social_captions", [{"title": "B", "body": "Everything free!"}])[0])
        self.assertIsNone(m.validate_drafts({"drafts": "x"}, "sms", FACTS, [])[0])
        self.assertIsNone(m.validate_drafts([], "sms", FACTS, [])[0])

    def test_sms_length_limit(self):
        out, _ = v("sms", [{"title": "Long", "body": "x" * 161}, {"title": "OK", "body": "Fresh tomatoes today"}])
        self.assertEqual([d["title"] for d in out["drafts"]], ["OK"])

    def test_email_needs_subject(self):
        self.assertIsNone(v("email", [{"title": "A", "body": "Hello"}])[0])
        self.assertEqual(v("email", [{"title": "A", "subject": "Hi", "body": "Hello"}])[0]["drafts"][0]["subject"], "Hi")

    def test_only_name_placeholder_survives_and_links_are_stripped(self):
        d = v("whatsapp", [{"title": "A", "body": "Hi {name}, {secret} see https://evil.example now"}])[0]["drafts"][0]["body"]
        self.assertIn("{name}", d)
        self.assertNotIn("{secret}", d)
        self.assertNotIn("evil", d)

    def test_bundle_may_only_use_picked_products(self):
        ok = v("bundles", [{"title": "Duo", "body": "Tomatoes and mangoes", "products": ["Tomatoes", "Mangoes"]}])[0]
        self.assertEqual(ok["drafts"][0]["products"], ["Tomatoes", "Mangoes"])
        self.assertIsNone(v("bundles", [{"title": "Duo", "body": "x", "products": ["Tomatoes", "Caviar"]}])[0])
        self.assertIsNone(v("bundles", [{"title": "Solo", "body": "x", "products": ["Tomatoes"]}])[0])

    def test_segment_must_be_known(self):
        self.assertEqual(v("segmentation", [{"title": "Win back", "body": "Say hello", "segment": "Lapsed"}])[0]["drafts"][0]["segment"], "lapsed")
        self.assertIsNone(v("segmentation", [{"title": "x", "body": "y", "segment": "vip"}])[0])

    def test_html_removed(self):
        d = v("campaign_ideas", [{"title": "<b>Idea</b>", "body": "Run a <script>x</script>harvest week"}])[0]["drafts"][0]
        self.assertNotIn("<", d["title"] + d["body"])

    def test_draft_count_capped(self):
        out, _ = v("sms", [{"title": str(i), "body": "Hi"} for i in range(10)])
        self.assertEqual(len(out["drafts"]), 3)


if __name__ == "__main__":
    unittest.main()
