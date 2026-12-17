import { authed } from "@/lib/session";
import TableScroll from "@/components/table-scroll";
import { formatMoney } from "@/lib/api";
import { card, errorBox, field, page } from "@/lib/ui";

const DATE = /^\d{4}-\d{2}-\d{2}$/;
type M = Record<string, number>;
type Data = {
  from: string; to: string;
  saas_revenue: { what: string; collected_minor_by_currency: M; outstanding_minor_by_currency: M; invoices_created: M; contracted_mrr_minor_by_currency: M; contracted_arr_minor_by_currency: M; arr_note: string; billing_payment_success_pct: number | null };
  subscriptions: { active_or_trialing: number; new_in_range: number; trialing_now: number; trials_ended_in_range: number; trials_converted_to_paid: number; trial_conversion_pct: number | null; cancelled_in_range: number; cancel_note: string };
  shop_sales: { what: string; sales_minor_by_currency: M; refunds_minor_by_currency: M; shops_with_sales: number; payment_attempts: M; payment_attempts_needing_review: number };
  marketplace_seller_funds: { what: string; by_currency: Record<string, { pending_minor: number; paid_minor: number; commission_minor: number }> };
  ai: { calls: number; failed_calls: number; estimated_cost_usd: number };
  shops: { total: number; by_status: M };
};
const na = "no data";
const money = (m: M) => (Object.keys(m).length === 0 ? formatMoney(0, "KES") : Object.entries(m).map(([c, v]) => formatMoney(v, c)).join(" + "));
const pct = (n: number | null) => (n === null ? na : `${n}%`);

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div style={{ ...card, flex: "1 1 170px", marginBottom: 0 }}>
      <div style={{ color: "#555", fontSize: ".9rem" }}>{label}</div>
      <div style={{ fontSize: "1.25rem", fontWeight: 600 }}>{value}</div>
      {note ? <div style={{ color: "#555", fontSize: ".85rem" }}>{note}</div> : null}
    </div>
  );
}
const Tiles = ({ children }: { children: React.ReactNode }) => <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", marginBottom: "1rem" }}>{children}</div>;

export default async function PlatformNumbers({ searchParams }: { searchParams: Promise<{ from?: string; to?: string }> }) {
  const sp = await searchParams;
  const qs = new URLSearchParams();
  if (sp.from && DATE.test(sp.from)) qs.set("from", sp.from);
  if (sp.to && DATE.test(sp.to)) qs.set("to", sp.to);
  const r = await authed<Data>(`/admin/analytics?${qs}`);
  if (!r.ok) return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  const d = r.data;
  return (
    <main style={page}>
      <h1>Platform numbers</h1>
      <form method="get" style={{ display: "flex", gap: ".5rem", alignItems: "center", flexWrap: "wrap", marginBottom: "1rem" }}>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" defaultValue={d.from} style={{ ...field, width: "auto", margin: 0 }} />
        <label htmlFor="to">To</label>
        <input id="to" name="to" type="date" defaultValue={d.to} style={{ ...field, width: "auto", margin: 0 }} />
        <button type="submit">Show</button>
      </form>
      <p>Three different kinds of money are shown separately and must not be added together. Every figure is counted from records in the database.</p>

      <h2>1. Platform revenue (SaaS)</h2>
      <p>{d.saas_revenue.what}</p>
      <Tiles>
        <Tile label="Collected in range" value={money(d.saas_revenue.collected_minor_by_currency)} />
        <Tile label="Outstanding now" value={money(d.saas_revenue.outstanding_minor_by_currency)} note="open, pending or under review" />
        <Tile label="Contracted MRR" value={money(d.saas_revenue.contracted_mrr_minor_by_currency)} />
        <Tile label="Contracted ARR" value={money(d.saas_revenue.contracted_arr_minor_by_currency)} />
        <Tile label="Billing payments that succeeded" value={pct(d.saas_revenue.billing_payment_success_pct)} />
      </Tiles>
      <p style={{ color: "#555", fontSize: ".9rem" }}>{d.saas_revenue.arr_note}</p>

      <h2>Subscriptions</h2>
      <Tiles>
        <Tile label="Active or trialing" value={String(d.subscriptions.active_or_trialing)} />
        <Tile label="New in range" value={String(d.subscriptions.new_in_range)} />
        <Tile label="Trials now" value={String(d.subscriptions.trialing_now)} />
        <Tile label="Trial conversion" value={pct(d.subscriptions.trial_conversion_pct)} note={`${d.subscriptions.trials_converted_to_paid} of ${d.subscriptions.trials_ended_in_range} trials that ended`} />
        <Tile label="Cancelled in range" value={String(d.subscriptions.cancelled_in_range)} />
      </Tiles>
      <p style={{ color: "#555", fontSize: ".9rem" }}>{d.subscriptions.cancel_note}</p>

      <h2>2. Shop sales (GMV)</h2>
      <p>{d.shop_sales.what}</p>
      <Tiles>
        <Tile label="Sales" value={money(d.shop_sales.sales_minor_by_currency)} note={`${d.shop_sales.shops_with_sales} shops sold`} />
        <Tile label="Refunds" value={money(d.shop_sales.refunds_minor_by_currency)} />
        <Tile label="Payments needing a person" value={String(d.shop_sales.payment_attempts_needing_review)} />
        <Tile label="Failed payment attempts" value={String(d.shop_sales.payment_attempts.failed ?? 0)} />
      </Tiles>

      <h2>3. Marketplace seller funds</h2>
      <p>{d.marketplace_seller_funds.what}</p>
      {Object.keys(d.marketplace_seller_funds.by_currency).length === 0 ? <p>No seller payouts were closed in this range.</p> : (
        <TableScroll label="Marketplace seller payouts">
          <table>
            <thead><tr><th scope="col">Currency</th><th scope="col">Owed to sellers</th><th scope="col">Paid by shops</th><th scope="col">Shop commission</th></tr></thead>
            <tbody>{Object.entries(d.marketplace_seller_funds.by_currency).map(([c, x]) => <tr key={c}><td>{c}</td><td>{formatMoney(x.pending_minor, c)}</td><td>{formatMoney(x.paid_minor, c)}</td><td>{formatMoney(x.commission_minor, c)}</td></tr>)}</tbody>
          </table>
        </TableScroll>
      )}

      <h2>Shops and AI</h2>
      <Tiles>
        <Tile label="Shops" value={String(d.shops.total)} note={Object.entries(d.shops.by_status).map(([k, n]) => `${n} ${k}`).join(", ")} />
        <Tile label="AI calls" value={String(d.ai.calls)} note={`${d.ai.failed_calls} failed`} />
        <Tile label="AI cost (estimate)" value={`US$${d.ai.estimated_cost_usd}`} />
      </Tiles>
    </main>
  );
}
