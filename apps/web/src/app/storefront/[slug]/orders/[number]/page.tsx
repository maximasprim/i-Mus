import Link from "next/link";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { payForOrder, reportProblem } from "@/app/storefront/actions";
import { Parcels } from "@/components/parcels";
import AutoRefresh from "../../auto-refresh";
import { formatMoney, storefrontCall, type OrderView } from "@/lib/api";
import { getOrderToken } from "@/lib/cart";
import { orderStatus, orderText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function OrderPage({
  params,
  searchParams,
}: {
  params: Promise<{ number: string }>;
  searchParams: Promise<{ error?: string; sent?: string; reported?: string }>;
}) {
  const { number: raw } = await params;
  const { error, sent, reported } = await searchParams;
  const lang = await getLang();
  const t = orderText(lang);
  const LABEL = orderStatus(lang);
  const number = Number(raw);
  if (!Number.isInteger(number) || number < 1) notFound();
  const token = await getOrderToken(number);
  if (!token) {
    return (
      <main style={page}>
        <h1>{t.title(raw)}</h1>
        <p>{t.onlyHere}</p>
        <p><Link href="/">{t.backShop}</Link></p>
      </main>
    );
  }
  const host = (await headers()).get("host") ?? "";
  const r = await storefrontCall<OrderView>(host, `/storefront/orders/${number}`, { orderToken: token });
  if (!r.ok) {
    if (r.status === 404) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const o = r.data;
  const ds = await storefrontCall<{ disputes: { id: string; reason_label: string; status: string; seller_reply: string | null; resolution_note: string | null }[]; reasons: Record<string, string> }>(host, `/storefront/orders/${number}/disputes`, { orderToken: token });
  const canReport = !["pending_payment", "payment_processing", "cancelled"].includes(o.status);
  const waiting = o.status === "payment_processing" || (sent && o.status === "pending_payment");

  return (
    <main style={page}>
      <p><Link href="/">{t.backShopArrow}</Link></p>
      <h1>{t.title(o.order_number)}</h1>
      {waiting ? <AutoRefresh /> : null}
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <div role="status" style={o.status === "paid" ? okBox : card}><strong>{LABEL[o.status] ?? o.status}</strong></div>

      <Parcels parcels={o.shipments} lang={lang} />

      <div style={card}>
        {o.items.map((i, n) => (
          <div key={n} style={{ display: "flex", justifyContent: "space-between" }}>
            <span>{i.quantity} × {i.name}{i.variant_label ? ` (${i.variant_label})` : ""}</span><span>{formatMoney(i.line_total_minor, o.currency)}</span>
          </div>
        ))}
        <hr />
        <div>{t.subtotal}: {formatMoney(o.subtotal_minor, o.currency)}</div>
        {o.discount_minor ? <div>{t.discount}{o.promotion_code ? ` (${o.promotion_code})` : ""}: −{formatMoney(o.discount_minor, o.currency)}</div> : null}
        {o.tax_minor > 0 ? <div>{t.tax}: {formatMoney(o.tax_minor, o.currency)}</div> : null}
        {o.delivery_fee_minor > 0 ? <div>{t.delivery}: {formatMoney(o.delivery_fee_minor, o.currency)}</div> : null}
        <div><strong>{t.total}: {formatMoney(o.total_minor, o.currency)}</strong></div>
      </div>

      {o.status === "pending_payment" ? (
        <form action={payForOrder} style={card}>
          <input type="hidden" name="number" value={o.order_number} />
          {sent ? <p>{t.resend}</p> : <p>{t.payPrompt}</p>}
          <label htmlFor="phone">{t.phoneCharge}</label>
          <input id="phone" name="phone" inputMode="tel" placeholder="0712 345 678" style={field} />
          <button type="submit" style={button}>{t.pay(formatMoney(o.total_minor, o.currency))}</button>
        </form>
      ) : null}
      {reported ? <div role="status" style={okBox}>{t.thanks}</div> : null}
      {ds.ok && ds.data.disputes.length > 0 ? (
        <div style={card}>
          <h2 style={{ fontSize: "1.1rem" }}>{t.yourReports}</h2>
          {ds.data.disputes.map((d) => (
            <p key={d.id}>
              <strong>{d.reason_label}</strong>: {d.status === "open" ? t.open : d.status === "seller_replied" ? t.replied : d.status === "resolved_refund" ? t.refund : t.closed}.
              {d.seller_reply ? <><br />{t.seller}: {d.seller_reply}</> : null}
              {d.resolution_note ? <><br />{t.shop}: {d.resolution_note}</> : null}
            </p>
          ))}
        </div>
      ) : null}
      {canReport && ds.ok ? (
        <details style={card}>
          <summary>{t.report}</summary>
          <form action={reportProblem}>
            <input type="hidden" name="number" value={o.order_number} />
            <label htmlFor="reason">{t.wrong}</label>
            <select id="reason" name="reason" required style={field}>
              {Object.entries(ds.data.reasons).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            <label htmlFor="product_id">{t.which}</label>
            <select id="product_id" name="product_id" style={field}>
              <option value="">{t.whole}</option>
              {o.items.filter((i) => i.product_id).map((i) => <option key={i.product_id} value={i.product_id}>{i.name}</option>)}
            </select>
            <label htmlFor="message">{t.tell}</label>
            <textarea id="message" name="message" required minLength={10} maxLength={1000} rows={4} style={field} />
            <button type="submit" style={button}>{t.send}</button>
          </form>
        </details>
      ) : null}
      {o.status === "payment_processing" ? <p>{t.checkPhone}</p> : null}
    </main>
  );
}
