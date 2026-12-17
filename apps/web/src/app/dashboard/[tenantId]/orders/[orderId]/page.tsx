import Link from "next/link";
import { notFound } from "next/navigation";
import { addShipment, markShipmentDelivered, recordRefund, removeShipment, resolvePayment, transitionOrder } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Detail = {
  id: string; number: number; status: string; customer_name: string; customer_phone: string; customer_email: string | null;
  delivery: { method: string; county?: string; town?: string; address_line?: string; instructions?: string };
  currency: string; subtotal_minor: number; discount_minor?: number; promotion_code?: string | null; tax_minor: number; delivery_fee_minor: number; total_minor: number;
  items: { product_id: string; name: string; variant_label?: string | null; sku: string | null; unit_price_minor: number; quantity: number; line_total_minor: number }[];
  history: { from: string | null; to: string; note: string | null; at: string }[];
};
type Parcel = { id: string; carrier: string; tracking_number: string | null; tracking_url: string | null; note: string | null; status: string; shipped_at: string; delivered_at: string | null };
type Money = { paid_minor: number; refunded_minor: number; refundable_minor: number };
type Refund = { id: string; amount_minor: number; currency: string; mpesa_reference: string; reason: string | null; created_at: string };
type Payment = { id: string; status: string; amount_minor: number; currency: string; phone: string; mpesa_receipt: string | null; result_desc: string | null; created_at: string };

// Mirrors the API's state machine, minus the states only the payment system may set. The API is the authority;
// this only decides which buttons to show.
const STAFF_NEXT: Record<string, string[]> = {
  pending_payment: ["cancelled"],
  payment_processing: ["cancelled"],
  paid: ["confirmed"],
  confirmed: ["processing"],
  processing: ["ready_for_dispatch"],
  ready_for_dispatch: ["dispatched"],
  dispatched: ["delivered", "return_requested"],
  delivered: ["return_requested"],
  return_requested: ["returned", "delivered"],
};
const human = (s: string) => s.replace(/_/g, " ");

export default async function OrderDetail({ params, searchParams }: { params: Promise<{ tenantId: string; orderId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId, orderId } = await params;
  const { error, saved } = await searchParams;
  const [o, pays, mon, refs, shp] = await Promise.all([
    authed<Detail>(`/tenants/${tenantId}/orders/${orderId}`),
    authed<Payment[]>(`/tenants/${tenantId}/orders/${orderId}/payments`),
    authed<Money>(`/tenants/${tenantId}/orders/${orderId}/money`),
    authed<Refund[]>(`/tenants/${tenantId}/orders/${orderId}/refunds`),
    authed<{ shipments: Parcel[] }>(`/tenants/${tenantId}/orders/${orderId}/shipments`),
  ]);
  if (!o.ok) {
    if (o.status === 404 || o.status === 403 || o.status === 422) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{o.message}</div></main>;
  }
  const d = o.data;
  const payments = pays.ok ? pays.data : [];
  const next = STAFF_NEXT[d.status] ?? [];
  const money = mon.ok ? mon.data : null;
  const refunds = refs.ok ? refs.data : [];
  const REFUNDABLE = ["paid", "confirmed", "processing", "ready_for_dispatch", "delivered", "returned", "refund_pending", "partially_refunded", "cancelled"];
  const canRefund = money !== null && money.refundable_minor > 0 && REFUNDABLE.includes(d.status);
  const parcels = shp.ok ? shp.data.shipments : [];
  const canShip = ["ready_for_dispatch", "dispatched", "delivered"].includes(d.status) && parcels.length < 10;
  const review = payments.filter((p) => p.status === "needs_review");

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/orders`}>← Orders</Link></p>
      <h1>Order {d.number}: {human(d.status)}</h1>
      <p><a href={`/dashboard/${tenantId}/pdf/receipt?order=${orderId}`}>Download receipt (PDF)</a></p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {review.length > 0 ? (
        <div role="alert" style={errorBox}>
          A payment needs a person to check it: the amount or receipt did not match this order. Compare with your M-Pesa statement before doing anything.
        </div>
      ) : null}

      <div style={card}>
        <strong>{d.customer_name}</strong> · {d.customer_phone}{d.customer_email ? ` · ${d.customer_email}` : ""}
        <div>
          {d.delivery.method === "delivery"
            ? `Delivery: ${[d.delivery.address_line, d.delivery.town, d.delivery.county].filter(Boolean).join(", ")}${d.delivery.instructions ? ` (${d.delivery.instructions})` : ""}`
            : "Pick up"}
        </div>
      </div>

      <div style={card}>
        {d.items.map((i) => (
          <div key={i.product_id} style={{ display: "flex", justifyContent: "space-between" }}>
            <span>{i.quantity} × {i.name}{i.variant_label ? ` — ${i.variant_label}` : ""}{i.sku ? ` (${i.sku})` : ""} @ {formatMoney(i.unit_price_minor, d.currency)}</span>
            <span>{formatMoney(i.line_total_minor, d.currency)}</span>
          </div>
        ))}
        <hr />
        <div>Subtotal {formatMoney(d.subtotal_minor, d.currency)}{d.discount_minor ? ` · Discount −${formatMoney(d.discount_minor, d.currency)}${d.promotion_code ? ` (${d.promotion_code})` : ""}` : ""} · Tax {formatMoney(d.tax_minor, d.currency)} · Delivery {formatMoney(d.delivery_fee_minor, d.currency)}</div>
        <div><strong>Total {formatMoney(d.total_minor, d.currency)}</strong></div>
      </div>

      {next.length > 0 ? (
        <form action={transitionOrder} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="order_id" value={d.id} />
          <label htmlFor="to">Move this order to</label>
          <select id="to" name="to" style={field}>{next.map((s) => <option key={s} value={s}>{human(s)}</option>)}</select>
          <label htmlFor="note">Note (optional)</label>
          <input id="note" name="note" maxLength={200} style={field} />
          <button type="submit" style={button}>Update order</button>
          <p style={{ color: "#555" }}>Paid and refund states are set automatically by the payment system, never by hand. Cancelling releases reserved stock; dispatching takes the units off the shelf.</p>
        </form>
      ) : <p style={{ color: "#555" }}>No further manual steps from this status.</p>}

      <h2>Parcels</h2>
      {parcels.length === 0 ? <p>Nothing sent yet. Adding the first parcel to an order that is ready to go marks it dispatched and emails the customer.</p> : null}
      {parcels.map((p) => (
        <div key={p.id} style={card}>
          <strong>{p.carrier}</strong> · {p.status}{p.tracking_number ? ` · ${p.tracking_number}` : ""}
          {p.tracking_url ? <> · <a href={p.tracking_url} target="_blank" rel="noopener noreferrer">tracking page</a></> : null}
          <div style={{ color: "#555", fontSize: ".9rem" }}>Sent {new Date(p.shipped_at).toLocaleString("en-KE")}{p.delivered_at ? ` · delivered ${new Date(p.delivered_at).toLocaleString("en-KE")}` : ""}{p.note ? ` · ${p.note}` : ""}</div>
          {p.status === "shipped" ? (
            <>
              <form action={markShipmentDelivered} style={{ display: "inline" }}>
                <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="order_id" value={d.id} /><input type="hidden" name="id" value={p.id} />
                <button type="submit" style={button}>Mark delivered</button>
              </form>{" "}
              <form action={removeShipment} style={{ display: "inline" }}>
                <input type="hidden" name="tenant_id" value={tenantId} /><input type="hidden" name="order_id" value={d.id} /><input type="hidden" name="id" value={p.id} />
                <button type="submit" style={button}>Remove (added by mistake)</button>
              </form>
            </>
          ) : null}
        </div>
      ))}
      {canShip ? (
        <form action={addShipment} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="order_id" value={d.id} />
          <label htmlFor="carrier">Carrier or rider</label>
          <input id="carrier" name="carrier" required maxLength={100} style={field} />
          <label htmlFor="tracking_number">Tracking number (optional)</label>
          <input id="tracking_number" name="tracking_number" maxLength={100} style={field} />
          <label htmlFor="tracking_url">Tracking link, https only (optional)</label>
          <input id="tracking_url" name="tracking_url" type="url" maxLength={600} style={field} />
          <label htmlFor="ship_note">Note for your team (optional, the customer does not see it)</label>
          <input id="ship_note" name="note" maxLength={500} style={field} />
          <label><input type="checkbox" name="notify" defaultChecked /> Email the customer{d.customer_email ? "" : " (no email on this order)"}</label>
          <button type="submit" style={button}>Add parcel</button>
        </form>
      ) : null}

      <h2>Payments</h2>
      {payments.length === 0 ? <p>No payment attempts yet.</p> : null}
      {payments.map((p) => (
        <div key={p.id} style={card}>
          {human(p.status)} · {formatMoney(p.amount_minor, p.currency)} · {p.phone}{p.mpesa_receipt ? ` · receipt ${p.mpesa_receipt}` : ""}
          <div style={{ color: "#555", fontSize: ".9rem" }}>{new Date(p.created_at).toLocaleString("en-KE")}{p.result_desc ? ` · ${p.result_desc}` : ""}</div>
          {p.status === "needs_review" ? (
            <form action={resolvePayment} style={{ marginTop: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="order_id" value={d.id} />
              <input type="hidden" name="attempt_id" value={p.id} />
              <label htmlFor={`rc-${p.id}`}>M-Pesa code from your statement (to confirm)</label>
              <input id={`rc-${p.id}`} name="receipt" maxLength={32} style={field} />
              <button type="submit" name="action" value="confirm" style={button}>Money arrived: confirm</button>{" "}
              <button type="submit" name="action" value="reject" style={button}>Money did not arrive: reject</button>
            </form>
          ) : null}
        </div>
      ))}

      <h2>Refunds</h2>
      {money ? <p>Paid {formatMoney(money.paid_minor, d.currency)} · Refunded {formatMoney(money.refunded_minor, d.currency)} · Still refundable {formatMoney(money.refundable_minor, d.currency)}</p> : null}
      {refunds.map((r) => (
        <div key={r.id} style={card}>
          {formatMoney(r.amount_minor, r.currency)} · code {r.mpesa_reference}{r.reason ? ` · ${r.reason}` : ""}
          <div style={{ color: "#555", fontSize: ".9rem" }}>{new Date(r.created_at).toLocaleString("en-KE")}</div>
        </div>
      ))}
      {canRefund ? (
        <form action={recordRefund} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="order_id" value={d.id} />
          <p style={{ color: "#555" }}>Send the refund from your M-Pesa first, then record it here with the transaction code. This page never sends money.</p>
          <label htmlFor="amount">Amount refunded (shillings)</label>
          <input id="amount" name="amount" inputMode="decimal" required style={field} />
          <label htmlFor="mpesa_reference">M-Pesa transaction code of the refund</label>
          <input id="mpesa_reference" name="mpesa_reference" required maxLength={64} style={field} />
          <label htmlFor="reason">Reason (optional)</label>
          <input id="reason" name="reason" maxLength={300} style={field} />
          <label><input type="checkbox" name="restock" /> The goods came back: put them on the shelf (only for a full refund of a dispatched order)</label>
          <button type="submit" style={button}>Record refund</button>
        </form>
      ) : null}

      <h2>History</h2>
      {d.history.map((h, n) => (
        <div key={n} style={{ marginBottom: ".4rem" }}>
          {new Date(h.at).toLocaleString("en-KE")}: {h.from ? `${human(h.from)} → ` : ""}{human(h.to)}{h.note ? ` (${h.note})` : ""}
        </div>
      ))}
    </main>
  );
}
