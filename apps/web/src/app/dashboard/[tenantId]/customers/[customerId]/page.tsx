import Link from "next/link";
import { notFound } from "next/navigation";
import { eraseCustomer, updateCustomer } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Customer = {
  id: string; name: string; phone: string; email: string | null; notes: string; tags: string[]; marketing_opt_in: boolean;
  orders: number; spent_minor: number; segment: string; first_order_at: string | null; last_order_at: string | null;
  recent_orders: { id: string; number: number; status: string; total_minor: number; currency: string; created_at: string }[];
};

export default async function CustomerPage({
  params, searchParams,
}: { params: Promise<{ tenantId: string; customerId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId, customerId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Customer>(`/tenants/${tenantId}/customers/${customerId}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 422 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const c = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/customers`}>← Customers</Link></p>
      <h1>{c.name || c.phone}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <p>{c.phone} · {c.segment} · {formatMoney(c.spent_minor, c.recent_orders[0]?.currency ?? "KES")} across {c.orders} paid order{c.orders === 1 ? "" : "s"}
        {c.last_order_at ? ` · last paid order ${new Date(c.last_order_at).toLocaleDateString("en-KE")}` : ""}</p>

      <form action={updateCustomer} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="customer_id" value={customerId} />
        <label htmlFor="name">Name</label>
        <input id="name" name="name" maxLength={120} defaultValue={c.name} style={field} />
        <label htmlFor="email">Email</label>
        <input id="email" name="email" type="email" maxLength={320} defaultValue={c.email ?? ""} style={field} />
        <label htmlFor="tags">Tags (comma separated, up to 10)</label>
        <input id="tags" name="tags" defaultValue={c.tags.join(", ")} style={field} />
        <label htmlFor="notes">Private notes (shoppers never see these)</label>
        <textarea id="notes" name="notes" rows={4} maxLength={2000} defaultValue={c.notes} style={field} />
        <p><label><input type="checkbox" name="marketing_opt_in" defaultChecked={c.marketing_opt_in} /> This customer has agreed to receive offers from the shop</label></p>
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>Orders</h2>
      {c.recent_orders.length === 0 ? <p>No orders.</p> : null}
      {c.recent_orders.map((o) => (
        <div key={o.id} style={{ ...card, display: "flex", justifyContent: "space-between" }}>
          <Link href={`/dashboard/${tenantId}/orders/${o.id}`}>Order {o.number}</Link>
          <span>{new Date(o.created_at).toLocaleDateString("en-KE")} · {o.status.replace(/_/g, " ")} · {formatMoney(o.total_minor, o.currency)}</span>
        </div>
      ))}

      <h2>Their personal data</h2>
      <div style={card}>
        <p><a href={`/dashboard/${tenantId}/data/customer?id=${customerId}`}>Download everything held about this customer (.json)</a></p>
        {c.phone.startsWith("erased-") ? <p>This customer's details have been erased.</p> : (
          <form action={eraseCustomer}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="customer_id" value={customerId} />
            <p>Erasing removes their name, phone, email, notes and delivery details from this record and from all their orders. The orders themselves, their totals and payments stay for your accounts. <strong>This cannot be undone.</strong> It is refused while they have an order in progress.</p>
            <label htmlFor="reason">Why (kept in the audit trail)</label>
            <input id="reason" name="reason" required minLength={3} maxLength={200} style={field} />
            <p><label><input type="checkbox" name="confirm" /> I understand this cannot be undone</label></p>
            <button type="submit" style={{ ...button, background: "#b91c1c" }}>Erase this customer</button>
          </form>
        )}
      </div>
    </main>
  );
}
