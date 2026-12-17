import Link from "next/link";
import TableScroll from "@/components/table-scroll";
import PrintButton from "@/components/print-button";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, field, page } from "@/lib/ui";

type Day = { date: string; sales: number; sales_minor: number; refunds_minor: number; net_minor: number };
type Totals = { sales: number; sales_minor: number; refunds_minor: number; net_minor: number; average_sale_minor: number };
type Sales = { from: string; to: string; currency: string; totals: Totals; previous: Totals; growth_net_pct: number | null; daily: Day[] };
type Top = { items: { product_id: string; name: string; units: number; revenue_minor: number }[] };
type Alerts = { threshold: number; items: { product_id: string; variant_id: string | null; name: string; variant_label: string | null; available: number }[] };

type Fc =
  | { ok: false; reason: string }
  | { ok: true; method: string; horizon_days: number; coverage_days: number; expected: number; low: number; high: number; confidence: string; caveats: string[]; weekday_pattern: Record<string, number> | null };
type Forecast = { revenue: Fc; units: Fc; products: { product_id: string; name: string; forecast: Fc }[] };

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div style={{ ...card, flex: "1 1 180px", marginBottom: 0 }}>
      <div style={{ color: "#555", fontSize: ".9rem" }}>{label}</div>
      <div style={{ fontSize: "1.4rem", fontWeight: 600 }}>{value}</div>
      {note ? <div style={{ color: "#555", fontSize: ".85rem" }}>{note}</div> : null}
    </div>
  );
}

export default async function Reports({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ from?: string; to?: string; ahead?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const qs = new URLSearchParams();
  if (sp.from && DATE.test(sp.from)) qs.set("from", sp.from);
  if (sp.to && DATE.test(sp.to)) qs.set("to", sp.to);
  const base = `/tenants/${tenantId}/analytics`;
  const ahead = ["7", "14", "30"].includes(sp.ahead ?? "") ? sp.ahead! : "14";
  const [sales, top, alerts, fc] = await Promise.all([
    authed<Sales>(`${base}/sales?${qs}`), authed<Top>(`${base}/top-products?${qs}`), authed<Alerts>(`${base}/stock-alerts?threshold=5`), authed<Forecast>(`${base}/forecast?days=${ahead}`),
  ]);
  if (!sales.ok) {
    if (sales.status === 404 || sales.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{sales.message}</div></main>;
  }
  const s = sales.data;
  const money = (n: number) => formatMoney(n, s.currency);
  const peak = Math.max(1, ...s.daily.map((d) => d.net_minor));
  const growth = s.growth_net_pct === null ? "no earlier sales to compare" : `${s.growth_net_pct >= 0 ? "+" : ""}${s.growth_net_pct}% vs the previous ${s.daily.length} days`;
  const csvQs = qs.toString() ? `?${qs}` : "";

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Reports</h1>
      <p><PrintButton /></p>
      <p>Figures come from the money record: paid orders count on the day payment was confirmed, refunds count on the day they were recorded. Days are Kenya time.</p>
      <form method="get" style={{ display: "flex", gap: ".5rem", alignItems: "center", flexWrap: "wrap", marginBottom: "1rem" }}>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" defaultValue={s.from} style={{ ...field, width: "auto", margin: 0 }} />
        <label htmlFor="to">To</label>
        <input id="to" name="to" type="date" defaultValue={s.to} style={{ ...field, width: "auto", margin: 0 }} />
        <button type="submit">Show</button>
      </form>

      <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <Tile label="Net sales" value={money(s.totals.net_minor)} note={growth} />
        <Tile label="Paid orders" value={String(s.totals.sales)} note={`average ${money(s.totals.average_sale_minor)}`} />
        <Tile label="Refunded" value={money(s.totals.refunds_minor)} />
      </div>

      <h2>Net sales per day</h2>
      <div role="img" aria-label={`Bar chart of net sales per day from ${s.from} to ${s.to}. Peak day ${money(peak === 1 ? 0 : peak)}.`}
        style={{ display: "flex", alignItems: "flex-end", gap: 2, height: 140, borderBottom: "1px solid #888" }}>
        {s.daily.map((d) => (
          <div key={d.date} title={`${d.date}: ${money(d.net_minor)}`}
            style={{ flex: 1, minWidth: 2, height: `${Math.max(d.net_minor > 0 ? 3 : 0, (d.net_minor / peak) * 100)}%`, background: "var(--accent, #14532d)" }} />
        ))}
      </div>
      <details style={{ margin: ".75rem 0 1.5rem" }}>
        <summary>Show the numbers</summary>
        <TableScroll label="Daily sales"><table style={{ borderCollapse: "collapse", width: "100%" }}>
          <thead><tr><th align="left">Day</th><th align="right">Orders</th><th align="right">Sales</th><th align="right">Refunds</th><th align="right">Net</th></tr></thead>
          <tbody>
            {s.daily.filter((d) => d.sales > 0 || d.refunds_minor > 0).map((d) => (
              <tr key={d.date}><td>{d.date}</td><td align="right">{d.sales}</td><td align="right">{money(d.sales_minor)}</td><td align="right">{money(d.refunds_minor)}</td><td align="right">{money(d.net_minor)}</td></tr>
            ))}
          </tbody>
        </table></TableScroll>
      </details>
      <p><a href={`/dashboard/${tenantId}/reports/csv/sales${csvQs}`}>Download daily sales (CSV)</a></p>

      <h2>Best-selling products</h2>
      {!top.ok || top.data.items.length === 0 ? <p>No paid orders in this period.</p> : (
        <TableScroll label="Top products"><table style={{ borderCollapse: "collapse", width: "100%" }}>
          <thead><tr><th align="left">Product</th><th align="right">Units</th><th align="right">Revenue</th></tr></thead>
          <tbody>{top.data.items.map((i) => <tr key={i.product_id}><td>{i.name}</td><td align="right">{i.units}</td><td align="right">{money(i.revenue_minor)}</td></tr>)}</tbody>
        </table></TableScroll>
      )}
      <p><a href={`/dashboard/${tenantId}/reports/csv/top-products${csvQs}`}>Download best sellers (CSV)</a> · refunds are not taken off individual products</p>

      <h2>Forecast (estimate)</h2>
      <p>A statistical estimate from your own paid sales, not a promise and not AI. Promotions, stock-outs and holidays are not accounted for. Next:{" "}
        {["7", "14", "30"].map((d) => <span key={d}>{d === ahead ? <strong>{d} days</strong> : <Link href={`?ahead=${d}`}>{d} days</Link>} </span>)}</p>
      {!fc.ok ? <p>The forecast is not available right now.</p> : !fc.data.units.ok ? <p role="note">{fc.data.units.reason}</p> : (
        <>
          <p>Expected sales: <strong>{fc.data.revenue.ok ? `${money(fc.data.revenue.expected)} (likely ${money(fc.data.revenue.low)} to ${money(fc.data.revenue.high)})` : "not enough data"}</strong>.
            {" "}Expected units: <strong>{fc.data.units.expected}</strong> (likely {fc.data.units.low} to {fc.data.units.high}).</p>
          <p style={{ color: "#555", fontSize: ".9rem" }}>Based on {fc.data.units.coverage_days} days of history; method: {fc.data.units.method}; confidence: {fc.data.units.confidence}. "Likely" means about 80% chance. {fc.data.units.caveats.join(" ")}</p>
          <TableScroll label="Low stock"><table style={{ borderCollapse: "collapse", width: "100%" }}>
            <thead><tr><th align="left">Product</th><th align="right">Expected units</th><th align="right">Likely range</th></tr></thead>
            <tbody>{fc.data.products.map((p) => (
              <tr key={p.product_id}><td>{p.name}</td>{p.forecast.ok ? <><td align="right">{p.forecast.expected}</td><td align="right">{p.forecast.low}–{p.forecast.high}</td></> : <td colSpan={2} align="right">not enough data</td>}</tr>
            ))}</tbody>
          </table></TableScroll>
        </>
      )}

      <h2>Running low (5 or fewer available)</h2>
      {!alerts.ok || alerts.data.items.length === 0 ? <p>Nothing is running low.</p> : (
        <TableScroll label="Forecast by product"><table style={{ borderCollapse: "collapse", width: "100%" }}>
          <thead><tr><th align="left">Product</th><th align="right">Available</th></tr></thead>
          <tbody>{alerts.data.items.map((i) => (
            <tr key={`${i.product_id}-${i.variant_id ?? ""}`}><td>{i.name}{i.variant_label ? ` — ${i.variant_label}` : ""}</td><td align="right">{i.available}</td></tr>
          ))}</tbody>
        </table></TableScroll>
      )}
    </main>
  );
}
