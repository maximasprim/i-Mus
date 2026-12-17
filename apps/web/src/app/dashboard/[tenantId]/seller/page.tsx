import Link from "next/link";
import { notFound } from "next/navigation";
import { deleteSellerDocument, replyToDispute, uploadSellerDocument, sellerAddProduct, sellerEditProduct, sellerPartStatus } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Me = { name: string; shop: string; status: string; commission_bps: number };
type Prod = { id: string; name: string; slug: string; description: string; price_minor: number; status: string };
type Payout = { id: string; from: string; to: string; currency: string; net_minor: number; status: string; reference: string | null };
type Stmt = { currency: string; from: string; to: string; statements: { units: number; gross_minor: number; refund_minor: number; commission_minor: number; net_to_seller_minor: number }[] };

type Part = { id: string; order_number: number; status: string; units: number; gross_minor: number; note: string; lines: { name: string; variant_label: string | null; quantity: number }[]; customer?: { name: string; phone: string; delivery: Record<string, string> } };
const NEXT: Record<string, { to: string; label: string }[]> = {
  new: [{ to: "accepted", label: "Accept" }, { to: "rejected", label: "Reject" }],
  accepted: [{ to: "packed", label: "Mark packed" }], packed: [{ to: "shipped", label: "Mark shipped" }], shipped: [{ to: "delivered", label: "Mark delivered" }],
};

export default async function SellerHome({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const me = await authed<Me>(`/tenants/${tenantId}/seller/me`);
  if (!me.ok) {
    if (me.status === 404 || me.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{me.message}</div></main>;
  }
  const [prods, pays, st, dis, ords, docs] = await Promise.all([
    authed<{ products: Prod[] }>(`/tenants/${tenantId}/seller/products`),
    authed<{ payouts: Payout[] }>(`/tenants/${tenantId}/seller/payouts`),
    authed<Stmt>(`/tenants/${tenantId}/seller/statements`),
    authed<{ disputes: { id: string; order_number: number; reason_label: string; message: string; status: string; seller_reply: string | null }[] }>(`/tenants/${tenantId}/seller/disputes`),
    authed<{ orders: Part[] }>(`/tenants/${tenantId}/seller/orders`),
    authed<{ verified: boolean; missing_labels: string[]; kinds: Record<string, string>; documents: { id: string; kind_label: string; filename: string; status: string; review_note: string }[] }>(`/tenants/${tenantId}/seller/documents`),
  ]);
  const s = st.ok ? st.data.statements[0] : undefined;
  const cur = st.ok ? st.data.currency : "KES";
  return (
    <main style={page}>
      <p><Link href="/dashboard">← Your stores</Link></p>
      <h1>{me.data.name} at {me.data.shop}</h1>
      <p>Status: {me.data.status}. The shop keeps {(me.data.commission_bps / 100).toFixed(2).replace(/\.?0+$/, "")}% of your sales as commission. This page is read-only; ask the shop to change anything.</p>
      <p><a href={`/dashboard/${tenantId}/pdf/my-statement`}>Download my statement for the last 30 days (PDF)</a></p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {dis.ok && dis.data.disputes.length > 0 ? (
        <section style={card}>
          <h2>Shopper reports</h2>
          {dis.data.disputes.map((d) => (
            <div key={d.id} style={{ marginBottom: "1rem" }}>
              <strong>Order #{d.order_number}: {d.reason_label}</strong> ({d.status.replace("_", " ")})
              <p>{d.message}</p>
              {d.seller_reply ? <p>Your reply: {d.seller_reply}</p> : d.status === "open" ? (
                <form action={replyToDispute}>
                  <input type="hidden" name="tenant_id" value={tenantId} />
                  <input type="hidden" name="dispute_id" value={d.id} />
                  <label htmlFor={`r-${d.id}`}>Your reply (the shop decides any refund)</label>
                  <textarea id={`r-${d.id}`} name="message" required minLength={5} maxLength={1000} rows={3} style={field} />
                  <button type="submit" style={button}>Send reply</button>
                </form>
              ) : null}
            </div>
          ))}
        </section>
      ) : null}
      <section style={card}>
        <h2>Verification</h2>
        {docs.ok ? (
          <>
            <p>{docs.data.verified ? <strong>You are verified.</strong> : <>Not verified yet. The shop still needs: {docs.data.missing_labels.join(", ")}.</>}</p>
            {docs.data.documents.length > 0 ? (
              <ul>{docs.data.documents.map((x) => (
                <li key={x.id}>{x.kind_label}: {x.filename} ({x.status}){x.review_note ? ` – ${x.review_note}` : ""}
                  {x.status !== "accepted" ? (
                    <form action={deleteSellerDocument} style={{ display: "inline", marginLeft: ".5rem" }}>
                      <input type="hidden" name="tenant_id" value={tenantId} />
                      <input type="hidden" name="document_id" value={x.id} />
                      <button type="submit" style={{ padding: ".2rem .5rem" }}>Delete</button>
                    </form>
                  ) : null}
                </li>
              ))}</ul>
            ) : null}
            <form action={uploadSellerDocument} encType="multipart/form-data">
              <input type="hidden" name="tenant_id" value={tenantId} />
              <label htmlFor="doc-kind">Document type</label>
              <select id="doc-kind" name="kind" required style={field}>{Object.entries(docs.data.kinds).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>
              <label htmlFor="doc-file">File (PDF or image, at most 3 MB)</label>
              <input id="doc-file" name="document" type="file" accept="application/pdf,image/png,image/jpeg,image/webp,image/gif" required style={field} />
              <button type="submit" style={button}>Upload</button>
            </form>
          </>
        ) : null}
      </section>
      <section style={card}>
        <h2>Orders to fulfil</h2>
        {ords.ok && ords.data.orders.length > 0 ? ords.data.orders.map((o) => (
          <div key={o.id} style={{ marginBottom: "1rem" }}>
            <strong>Order #{o.order_number}</strong> ({o.status}): {o.units} unit(s), {formatMoney(o.gross_minor, cur)}
            <ul>{o.lines.map((l, i) => <li key={i}>{l.quantity} × {l.name}{l.variant_label ? ` (${l.variant_label})` : ""}</li>)}</ul>
            {o.customer ? <p>Deliver to {o.customer.name}, {o.customer.phone}. {[o.customer.delivery.address_line, o.customer.delivery.county].filter(Boolean).join(", ") || "Pickup"}</p> : <p style={{ color: "#555" }}>Accept the order to see the customer&apos;s delivery details.</p>}
            {o.note ? <p>Note: {o.note}</p> : null}
            {(NEXT[o.status] ?? []).length > 0 ? (
              <form action={sellerPartStatus}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="part_id" value={o.id} />
                <label htmlFor={`pn-${o.id}`}>Note (required if you reject)</label>
                <input id={`pn-${o.id}`} name="note" maxLength={300} style={field} />
                {(NEXT[o.status] ?? []).map((n) => <button key={n.to} type="submit" name="to" value={n.to} style={button}>{n.label}</button>)}
              </form>
            ) : null}
          </div>
        )) : <p>No paid orders for you yet.</p>}
      </section>
      <section style={card}>
        <h2>Last 30 days{st.ok ? ` (${st.data.from} to ${st.data.to})` : ""}</h2>
        {s ? (
          <p>{s.units} units sold for {formatMoney(s.gross_minor, cur)}. Refunds {formatMoney(s.refund_minor, cur)}. Commission {formatMoney(s.commission_minor, cur)}. <strong>Your share {formatMoney(s.net_to_seller_minor, cur)}.</strong></p>
        ) : <p>No sales in this period.</p>}
      </section>
      <section style={card}>
        <h2>Payouts</h2>
        {pays.ok && pays.data.payouts.length > 0 ? (
          <ul>{pays.data.payouts.map((p) => <li key={p.id}>{p.from} to {p.to}: {formatMoney(p.net_minor, p.currency)} ({p.status}{p.reference ? `, reference ${p.reference}` : ""})</li>)}</ul>
        ) : <p>No payouts yet.</p>}
      </section>
      <section style={card}>
        <h2>Your products</h2>
        <p>Products you add start as drafts. The shop reviews them and decides when to publish.</p>
        {prods.ok && prods.data.products.map((p) => (
          <details key={p.id} style={{ marginBottom: ".75rem" }}>
            <summary>{p.name}: {formatMoney(p.price_minor, cur)} ({p.status})</summary>
            <form action={sellerEditProduct}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="product_id" value={p.id} />
              <label htmlFor={`pn-${p.id}`}>Name</label>
              <input id={`pn-${p.id}`} name="name" required defaultValue={p.name} maxLength={200} style={field} />
              <label htmlFor={`pd-${p.id}`}>Description</label>
              <textarea id={`pd-${p.id}`} name="description" rows={3} defaultValue={p.description} style={field} />
              <label htmlFor={`pp-${p.id}`}>Price ({cur})</label>
              <input id={`pp-${p.id}`} name="price" inputMode="decimal" required defaultValue={String(p.price_minor / 100)} style={field} />
              <button type="submit" style={button}>Save</button>
            </form>
          </details>
        ))}
        {prods.ok && prods.data.products.length === 0 ? <p>You have no products yet.</p> : null}
        {me.data.status === "approved" ? (
          <form action={sellerAddProduct}>
            <h3>Add a product</h3>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <label htmlFor="np-name">Name</label>
            <input id="np-name" name="name" required maxLength={200} style={field} />
            <label htmlFor="np-slug">Web address (letters, numbers, hyphens)</label>
            <input id="np-slug" name="slug" required pattern="[a-z0-9][a-z0-9-]{1,59}" style={field} />
            <label htmlFor="np-desc">Description</label>
            <textarea id="np-desc" name="description" rows={3} style={field} />
            <label htmlFor="np-price">Price ({cur})</label>
            <input id="np-price" name="price" inputMode="decimal" required style={field} />
            <button type="submit" style={button}>Add as draft</button>
          </form>
        ) : null}
      </section>
    </main>
  );
}
