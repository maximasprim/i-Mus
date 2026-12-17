import re
import unittest
import zlib

from app.core import pdf, pdf_docs


def page_text(data: bytes) -> str:
    """All text shown on all pages, read back out of the compressed content streams."""
    out = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", data, re.S):
        out.append(zlib.decompress(m.group(1)).decode("latin-1"))
    return "\n".join(out)


class TestPdf(unittest.TestCase):
    def test_valid_structure(self):
        d = pdf.Pdf("T").render()
        self.assertTrue(d.startswith(b"%PDF-1.4"))
        self.assertTrue(d.rstrip().endswith(b"%%EOF"))
        start = int(re.search(rb"startxref\n(\d+)", d).group(1))
        self.assertTrue(d[start:].startswith(b"xref"))
        n = int(re.search(rb"/Size (\d+)", d).group(1))
        offsets = re.findall(rb"(\d{10}) 00000 n", d)
        self.assertEqual(len(offsets), n - 1)
        for i, off in enumerate(offsets, 1):
            self.assertTrue(d[int(off):].startswith(b"%d 0 obj" % i))

    def test_escaping_and_non_latin(self):
        p = pdf.Pdf("T")
        p.text(50, "a (b) \\ c é 日", 10)
        t = page_text(p.render())
        self.assertIn("(a \\(b\\) \\\\ c \xe9 ?)", t)

    def test_table_paginates_and_repeats_header(self):
        p = pdf.Pdf("T")
        p.table([("Name", 200, "left"), ("N", 50, "right")], [[f"row{i}", str(i)] for i in range(200)])
        d = p.render()
        self.assertGreater(int(re.search(rb"/Count (\d+)", d).group(1)), 1)
        t = page_text(d)
        self.assertGreater(t.count("(Name)"), 1)
        self.assertIn("(row199)", t)
        self.assertIn("Page 2 of", t)

    def test_fit_shortens(self):
        s = pdf.fit("x" * 200, 100, 10)
        self.assertTrue(s.endswith("...") and pdf.width(s, 10) <= 100)
        self.assertEqual(pdf.fit("short", 100, 10), "short")


class TestDocs(unittest.TestCase):
    def test_money_formatting(self):
        self.assertEqual(pdf_docs.money(123456, "KES"), "KES 1,234.56")
        self.assertEqual(pdf_docs.money(-5, "KES"), "KES -0.05")

    def test_statement(self):
        st = [{"name": "Mama Mboga", "units": 3, "gross_minor": 50000, "refund_minor": 5000, "commission_bps": 1000, "commission_minor": 4500, "net_to_seller_minor": 40500, "vendor_id": "v"},
              {"name": "Duka", "units": 1, "gross_minor": 10000, "refund_minor": 0, "commission_bps": 1000, "commission_minor": 1000, "net_to_seller_minor": 9000, "vendor_id": "w"}]
        tot = {"units": 4, "gross_minor": 60000, "refund_minor": 5000, "commission_minor": 5500, "net_to_seller_minor": 49500}
        t = page_text(pdf_docs.statement_pdf("Farm Shop", "2026-10-01", "2026-10-31", "KES", st, tot))
        for needle in ("Farm Shop", "Mama Mboga", "KES 405.00", "KES 495.00", "10.00%", "(Total)"):
            self.assertIn(needle, t)

    def test_empty_statement_says_so(self):
        t = page_text(pdf_docs.statement_pdf("Farm", "2026-10-01", "2026-10-31", "KES", [], {"units": 0, "gross_minor": 0, "refund_minor": 0, "commission_minor": 0, "net_to_seller_minor": 0}, seller_view=True))
        self.assertIn("No sales or refunds", t)

    def test_receipt(self):
        order = {"number": 17, "status": "pending_payment", "customer_name": "Wanjiru", "customer_phone": "254712345678", "currency": "KES", "created_at": "2026-10-28T10:00:00",
                 "delivery": {"method": "delivery", "address_line": "Gate 4", "town": "Naivasha", "county": "Nakuru"}, "subtotal_minor": 30000, "discount_minor": 3000, "promotion_code": "KARIBU10",
                 "tax_minor": 4320, "delivery_fee_minor": 20000, "total_minor": 51320,
                 "items": [{"name": "Tomatoes", "variant_label": "1 kg", "unit_price_minor": 15000, "quantity": 2, "line_total_minor": 30000}]}
        t = page_text(pdf_docs.receipt_pdf("Farm Shop", {"email": "farm@example.com", "phone": "254712345678", "town": "Naivasha", "county": "Nakuru"}, order))
        for needle in ("Receipt for order 17", "Tomatoes \\(1 kg\\)", "KES 513.20", "KES -30.00", "KARIBU10", "Gate 4", "farm@example.com"):
            self.assertIn(needle, t)


if __name__ == "__main__":
    unittest.main()
