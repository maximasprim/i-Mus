import Link from "next/link";
import TableScroll from "@/components/table-scroll";
import PrintButton from "@/components/print-button";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, page } from "@/lib/ui";

type Row = { vendor_id: string; name: string; commission_bps: number; units: number; gross_minor: number; refund_minor: number; commission_minor: number; net_to_seller_minor: number };
type Data = { from: string; to: string; currency: string; statements: Row[]; totals: Omit<Row, "vendor_id" | "name" | "commission_bps">; notes: string[] };

export default async function Statements({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ from?: string; to?: string }> }) {
  const { tenantId } = await params;
  const { from, to } = await searchParams;
  const qs = new URLSearchParams();
  if (from) qs.set("from", from);
  if (to) qs.set("to", to);
  const r = await authed<Data>(`/tenants/${tenantId}/vendors/statements${qs.size ? `?${qs}` : ""}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  const m = (n: number) => formatMoney(n, d.currency);
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/vendors`}>← Marketplace sellers</Link></p>
      <h1>Seller statements</h1>
      <p><PrintButton /> <a href={`/dashboard/${tenantId}/pdf/seller-statements?from=${d.from}&to=${d.to}`}>Download as PDF</a></p>
      <form method="get" style={card}>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" defaultValue={d.from} style={field} />
        <label htmlFor="to">To</label>
        <input id="to" name="to" type="date" defaultValue={d.to} style={field} />
        <button type="submit" style={button}>Show</button>
      </form>
      <ul>{d.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      {d.statements.length === 0 ? <p>No seller sales were paid in this period.</p> : (
        <TableScroll label="Seller statements"><table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead><tr><th align="left">Seller</th><th align="right">Units</th><th align="right">Sales</th><th align="right">Refunds</th><th align="right">Rate</th><th align="right">Commission</th><th align="right">Seller share</th></tr></thead>
          <tbody>
            {d.statements.map((s) => (
              <tr key={s.vendor_id}><td>{s.name}</td><td align="right">{s.units}</td><td align="right">{m(s.gross_minor)}</td><td align="right">{m(s.refund_minor)}</td><td align="right">{s.commission_bps / 100}%</td><td align="right">{m(s.commission_minor)}</td><td align="right">{m(s.net_to_seller_minor)}</td></tr>
            ))}
            <tr style={{ fontWeight: 700 }}><td>Total</td><td align="right">{d.totals.units}</td><td align="right">{m(d.totals.gross_minor)}</td><td align="right">{m(d.totals.refund_minor)}</td><td /><td align="right">{m(d.totals.commission_minor)}</td><td align="right">{m(d.totals.net_to_seller_minor)}</td></tr>
          </tbody>
        </table></TableScroll>
      )}
    </main>
  );
}
