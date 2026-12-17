import Link from "next/link";
import TableScroll from "@/components/table-scroll";
import PrintButton from "@/components/print-button";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, page } from "@/lib/ui";

type Row = { vendor_id: string; name: string; orders: number; delivered: number; rejected: number; still_new: number; acceptance_rate_pct: number | null; delivered_rate_pct: number | null; disputes: number; dispute_rate_pct: number | null; gross_minor: number; refund_minor: number; refund_rate_pct: number | null };
type Data = { from: string; to: string; currency: string; vendors: Row[] };
const rate = (v: number | null) => (v === null ? "no data" : `${v}%`);

export default async function Performance({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ from?: string; to?: string }> }) {
  const { tenantId } = await params;
  const { from, to } = await searchParams;
  const qs = new URLSearchParams();
  if (from) qs.set("from", from);
  if (to) qs.set("to", to);
  const r = await authed<Data>(`/tenants/${tenantId}/vendors/performance${qs.size ? `?${qs}` : ""}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/vendors`}>← Marketplace sellers</Link></p>
      <h1>Seller performance</h1>
      <p><PrintButton /></p>
      <form method="get" style={card}>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" defaultValue={d.from} style={field} />
        <label htmlFor="to">To</label>
        <input id="to" name="to" type="date" defaultValue={d.to} style={field} />
        <button type="submit" style={button}>Show</button>
      </form>
      <p style={{ color: "#555" }}>Orders are counted by when the seller&apos;s part was created. A rate says &quot;no data&quot; when there is nothing to base it on.</p>
      {d.vendors.length === 0 ? <p>No active sellers.</p> : (
        <TableScroll label="Seller performance"><table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead><tr><th align="left">Seller</th><th align="right">Orders</th><th align="right">Accepted</th><th align="right">Delivered</th><th align="right">Reports</th><th align="right">Sales</th><th align="right">Refunded</th></tr></thead>
          <tbody>
            {d.vendors.map((v) => (
              <tr key={v.vendor_id}>
                <td>{v.name}</td><td align="right">{v.orders}{v.still_new ? ` (${v.still_new} waiting)` : ""}</td><td align="right">{rate(v.acceptance_rate_pct)}</td><td align="right">{rate(v.delivered_rate_pct)}</td>
                <td align="right">{v.disputes} ({rate(v.dispute_rate_pct)})</td><td align="right">{formatMoney(v.gross_minor, d.currency)}</td><td align="right">{formatMoney(v.refund_minor, d.currency)} ({rate(v.refund_rate_pct)})</td>
              </tr>
            ))}
          </tbody>
        </table></TableScroll>
      )}
    </main>
  );
}
