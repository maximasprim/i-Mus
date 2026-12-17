"""The documents we make as PDF files. Pure: dictionaries in, bytes out (the routes fetch the data and check permission)."""
from app.core.pdf import MARGIN, PAGE_W, Pdf

RIGHT = PAGE_W - MARGIN


def money(minor: int, currency: str) -> str:
    sign = "-" if minor < 0 else ""
    minor = abs(int(minor))
    return f"{currency} {sign}{minor // 100:,}.{minor % 100:02d}"


def statement_pdf(shop: str, start: str, end: str, currency: str, statements: list[dict], totals: dict | None, *, seller_view: bool = False) -> bytes:
    pdf = Pdf(f"Seller statement {start} to {end}", footer=f"{shop} - generated from recorded orders and refunds; no money moves from this document")
    pdf.text(MARGIN, shop, 11, True, advance=20)
    pdf.text(MARGIN, "Statement of sales and commission" if seller_view else "Seller statements", 18, True, advance=22)
    pdf.text(MARGIN, f"Period: {start} to {end}   Currency: {currency}", 10, advance=18)
    pdf.table(
        [("Seller", 150, "left"), ("Units", 40, "right"), ("Sales", 80, "right"), ("Refunds", 70, "right"), ("Rate", 40, "right"), ("Commission", 80, "right"), ("To seller", 85, "right")],
        [[s["name"], str(s["units"]), money(s["gross_minor"], currency), money(-s["refund_minor"], currency) if s["refund_minor"] else money(0, currency),
          f"{s['commission_bps'] / 100:.2f}%", money(s["commission_minor"], currency), money(s["net_to_seller_minor"], currency)] for s in statements]
        + ([["Total", str(totals["units"]), money(totals["gross_minor"], currency), money(-totals["refund_minor"], currency), "", money(totals["commission_minor"], currency),
             money(totals["net_to_seller_minor"], currency)]] if totals and len(statements) > 1 else []),
        size=8.5, bold_last=bool(totals and len(statements) > 1),
    )
    pdf.space(12)
    if not statements:
        pdf.paragraph("No sales or refunds were recorded for this period.")
    pdf.paragraph("Sales are orders whose payment was recorded in the period. Refunds recorded in the period are subtracted, shared across an order's items by value. "
                  "Commission is charged on sales less refunds, at the seller's current rate. A negative amount means refunds were larger than sales in the period.", size=8.5)
    return pdf.render()


def receipt_pdf(shop: str, contact: dict, order: dict) -> bytes:
    cur = order["currency"]
    pdf = Pdf(f"Receipt - order {order['number']}", footer=f"{shop} - order {order['number']}")
    pdf.text(MARGIN, shop, 14, True, advance=17)
    for line in (contact.get("email"), contact.get("phone"), ", ".join(x for x in (contact.get("town"), contact.get("county")) if x)):
        if line:
            pdf.text(MARGIN, line, 9, advance=12)
    pdf.space(10)
    pdf.text(MARGIN, f"Receipt for order {order['number']}", 18, True, advance=22)
    pdf.text(MARGIN, f"Date: {str(order['created_at'])[:10]}   Status: {order['status'].replace('_', ' ')}", 10, advance=14)
    pdf.text(MARGIN, f"Customer: {order['customer_name']}   Phone: {order['customer_phone']}", 10, advance=14)
    d = order.get("delivery") or {}
    if d.get("method") == "delivery":
        pdf.text(MARGIN, "Delivery to: " + ", ".join(x for x in (d.get("address_line"), d.get("town"), d.get("county")) if x), 10, advance=14)
    elif d:
        pdf.text(MARGIN, "Pick up", 10, advance=14)
    pdf.space(8)
    pdf.table(
        [("Item", 250, "left"), ("Price", 80, "right"), ("Qty", 40, "right"), ("Total", 100, "right")],
        [[i["name"] + (f" ({i['variant_label']})" if i.get("variant_label") else ""), money(i["unit_price_minor"], cur), str(i["quantity"]), money(i["line_total_minor"], cur)] for i in order["items"]],
        size=9.5,
    )
    pdf.space(8)
    rows = [("Subtotal", order["subtotal_minor"])]
    if order.get("discount_minor"):
        rows.append((f"Discount{' (' + order['promotion_code'] + ')' if order.get('promotion_code') else ''}", -order["discount_minor"]))
    if order.get("delivery_fee_minor"):
        rows.append(("Delivery", order["delivery_fee_minor"]))
    if order.get("tax_minor"):
        rows.append(("Tax", order["tax_minor"]))
    for label, amount in rows:
        pdf.ensure(14)
        pdf.text(RIGHT - 110, label, 10, align="right")
        pdf.text(RIGHT, money(amount, cur), 10, align="right", advance=14)
    pdf.ensure(20)
    pdf.line(RIGHT - 220, RIGHT)
    pdf.text(RIGHT - 110, "Total", 12, True, align="right")
    pdf.text(RIGHT, money(order["total_minor"], cur), 12, True, align="right", advance=20)
    pdf.paragraph("Thank you for your order.", size=10)
    return pdf.render()
