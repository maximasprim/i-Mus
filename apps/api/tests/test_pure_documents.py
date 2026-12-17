import unittest

from app.marketplace import document_rules as r

PDF = b"%PDF-1.4\n%fake"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 10


class Documents(unittest.TestCase):
    def test_type_from_bytes_not_name(self):
        self.assertEqual(r.sniff(PDF), "application/pdf")
        self.assertEqual(r.sniff(PNG), "image/png")
        self.assertIsNone(r.sniff(b"<html><script>alert(1)</script>"))

    def test_upload_problems(self):
        self.assertIsNone(r.upload_problem(PDF, "id_document", 0))
        self.assertIsNotNone(r.upload_problem(PDF, "passport_photo", 0))
        self.assertIsNotNone(r.upload_problem(b"", "id_document", 0))
        self.assertIsNotNone(r.upload_problem(b"MZ\x90\x00", "id_document", 0))
        self.assertIsNotNone(r.upload_problem(PDF + b"x" * r.MAX_BYTES, "id_document", 0))
        self.assertIsNotNone(r.upload_problem(PDF, "id_document", r.MAX_PER_VENDOR))

    def test_filename_cleaning(self):
        self.assertEqual(r.clean_filename("../../etc/pass wd<>.exe", "application/pdf"), "pass wd.pdf")
        self.assertEqual(r.clean_filename("", "image/png"), "document.png")
        self.assertEqual(r.clean_filename("C:\\Users\\me\\id card.jpg", "image/jpeg"), "id card.jpg")

    def test_review(self):
        self.assertEqual(r.review_problem("accept", "")[0], {"status": "accepted", "note": ""})
        self.assertIsNone(r.review_problem("reject", "")[0])
        self.assertEqual(r.review_problem("reject", "Blurry <b>scan</b>")[0], {"status": "rejected", "note": "Blurry scan"})
        self.assertIsNone(r.review_problem("maybe", "x")[0])
        self.assertTrue(r.can_review("pending") and not r.can_review("accepted"))
        self.assertTrue(r.can_delete("rejected") and not r.can_delete("accepted"))

    def test_verification_needs_every_required_kind_accepted(self):
        self.assertFalse(r.verification([])["verified"])
        self.assertFalse(r.verification([{"kind": "id_document", "status": "accepted"}, {"kind": "business_registration", "status": "pending"}])["verified"])
        ok = r.verification([{"kind": "id_document", "status": "accepted"}, {"kind": "business_registration", "status": "accepted"}, {"kind": "other", "status": "rejected"}])
        self.assertTrue(ok["verified"] and ok["missing"] == [])
        self.assertEqual(r.verification([{"kind": "id_document", "status": "accepted"}])["missing"], ["business_registration"])


class TestRetention(unittest.TestCase):
    from datetime import datetime, timedelta, timezone
    NOW = datetime(2026, 10, 25, tzinfo=timezone.utc)

    def due(self, **kw):
        base = dict(days=30, doc_status="rejected", vendor_status="approved", reviewed_at=self.NOW - self.timedelta(days=31), created_at=self.NOW - self.timedelta(days=90), now=self.NOW)
        base.update(kw)
        return r.retention_due(**base)

    def test_off_by_default(self):
        self.assertFalse(self.due(days=0))

    def test_rejected_document_after_the_period(self):
        self.assertTrue(self.due())
        self.assertFalse(self.due(reviewed_at=self.NOW - self.timedelta(days=29)))

    def test_accepted_documents_of_a_trading_seller_are_kept(self):
        self.assertFalse(self.due(doc_status="accepted"))
        self.assertFalse(self.due(doc_status="pending", vendor_status="suspended"))

    def test_every_document_of_a_rejected_seller_goes(self):
        self.assertTrue(self.due(doc_status="accepted", vendor_status="rejected"))

    def test_unreviewed_uses_upload_time_and_naive_dates_work(self):
        self.assertTrue(self.due(reviewed_at=None, doc_status="pending", vendor_status="rejected"))
        self.assertTrue(self.due(reviewed_at=(self.NOW - self.timedelta(days=40)).replace(tzinfo=None)))


if __name__ == "__main__":
    unittest.main()
