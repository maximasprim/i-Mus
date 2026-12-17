import Link from "next/link";
import { notFound } from "next/navigation";
import { saveAbandonedSettings } from "@/app/actions";
import TableScroll from "@/components/table-scroll";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Data = {
  settings: { enabled: boolean; delay_minutes: number; max_delay_minutes: number };
  hold_minutes: number;
  orders: { id: string; number: number; customer_name: string; customer_phone: string; has_email: boolean; total_minor: number; currency: string; waiting_minutes: number; hold_left_minutes: number; reminded_at: string | null }[];
};

export default async function Unpaid({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/abandoned`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Unpaid orders</h1>
      <p>Orders a shopper placed but has not paid for. Their items stay reserved for {d.hold_minutes} minutes, then the order is cancelled and the stock goes back on sale.</p>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <form action={saveAbandonedSettings} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label><input type="checkbox" name="enabled" defaultChecked={d.settings.enabled} /> Email shoppers who have not paid (once per order, only if they gave an email address)</label>
        <label htmlFor="delay">Wait this many minutes first (10 to {d.settings.max_delay_minutes})</label>
        <input id="delay" name="delay_minutes" type="number" min={10} max={d.settings.max_delay_minutes} defaultValue={d.settings.delay_minutes} style={{ ...field, width: "7rem" }} />
        <button type="submit" style={button}>Save</button>
      </form>
      <h2>Waiting now</h2>
      {d.orders.length === 0 ? <p>No unpaid orders are waiting right now.</p> : (
        <TableScroll label="Unpaid orders">
          <table>
            <thead><tr><th scope="col">Order</th><th scope="col">Customer</th><th scope="col">Phone</th><th scope="col">Total</th><th scope="col">Waiting</th><th scope="col">Items held for</th><th scope="col">Reminder</th></tr></thead>
            <tbody>
              {d.orders.map((o) => (
                <tr key={o.id}>
                  <td><Link href={`/dashboard/${tenantId}/orders/${o.id}`}>#{o.number}</Link></td>
                  <td>{o.customer_name}</td>
                  <td><a href={`tel:${o.customer_phone}`}>{o.customer_phone}</a></td>
                  <td>{formatMoney(o.total_minor, o.currency)}</td>
                  <td>{o.waiting_minutes} min</td>
                  <td>{o.hold_left_minutes} min</td>
                  <td>{o.reminded_at ? `sent ${new Date(o.reminded_at).toLocaleTimeString("en-KE", { hour: "2-digit", minute: "2-digit" })}` : o.has_email ? (d.settings.enabled ? "due" : "off") : "no email"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}
    </main>
  );
}
