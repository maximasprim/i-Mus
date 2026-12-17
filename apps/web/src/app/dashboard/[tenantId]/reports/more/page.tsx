import Link from "next/link";
import { notFound } from "next/navigation";
import TableScroll from "@/components/table-scroll";
import PrintButton from "@/components/print-button";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, field, page } from "@/lib/ui";

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const na = "no data";
const pct = (n: number | null | undefined) => (n === null || n === undefined ? na : `${n}%`);
const hrs = (n: number | null | undefined) => (n === null || n === undefined ? na : `${n} h`);

type Cat = { total_minor: number; items: { category: string; units: number; revenue_minor: number; share_pct: number | null }[] };
type Margin = { note: string; margin_pct: number | null; profit_minor: number; revenue_with_cost_minor: number; products_without_cost: number; rows: { name: string; units: number; revenue_minor: number; cost_minor: number | null; profit_minor: number | null; margin_pct: number | null }[] };
type Cust = { note: string; orders: number; customers: number; repeat_customers: number; repeat_rate_pct: number | null; average_order_minor: number | null; orders_per_customer: number | null; spend_per_customer_minor: number | null; lifetime_value_estimate_minor: number | null; top_customers: { customer: string; orders: number; spent_minor: number }[] };
type Ref = { note: string; refunds: number; refunded_minor: number; sales_minor: number; refund_rate_pct: number | null; orders_return_requested: number; orders_returned: number; orders_cancelled: number };
type Rec = { note: string; ledger_sales_minor: number; ledger_refunds_minor: number; confirmed_payments_minor: number; difference_minor: number; needs_review_count: number; needs_review_minor: number; agrees: boolean; paid_orders_without_sale_entry: { order: number; total_minor: number; status: string }[]; sale_entry_differs_from_order_total: { order: number; order_total_minor: number; ledger_minor: number }[] };
type Tax = { note: string; orders: number; taxable_sales_minor: number; tax_collected_minor: number; delivery_fees_minor: number; total_minor: number };
type Spread = { count: number; average_hours: number | null; median_hours: number | null; p90_hours: number | null };
type Ful = { orders_paid: number; paid_to_dispatched: Spread; dispatched_to_delivered: Spread; dispatched_pct: number | null; delivered_pct: number | null };
type Turn = { note: string; overall: { turnover: number | null; days_of_cover: number | null }; items: { name: string; units_sold: number; on_hand: number; turnover: number | null; days_of_cover: number | null }[] };
type Sup = { note: string; items: { supplier: string; orders: number; spend_minor: number; on_time_pct: number | null; fill_rate_pct: number | null; judged_for_timing: number }[] };
type Costs = { note: string; plan: { name: string; status: string; paid_until: string | null } | null; subscription_paid: { invoices: number; amount_minor: number }; ai: { calls: number; estimated_cost_usd: number; by_feature: { feature: string; calls: number; estimated_cost_usd: number }[] } };

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div style={{ ...card, flex: "1 1 160px", marginBottom: 0 }}>
      <div style={{ color: "#555", fontSize: ".9rem" }}>{label}</div>
      <div style={{ fontSize: "1.3rem", fontWeight: 600 }}>{value}</div>
      {note ? <div style={{ color: "#555", fontSize: ".85rem" }}>{note}</div> : null}
    </div>
  );
}
const Tiles = ({ children }: { children: React.ReactNode }) => <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", marginBottom: "1rem" }}>{children}</div>;
const Note = ({ children }: { children: React.ReactNode }) => <p style={{ color: "#555", fontSize: ".9rem" }}>{children}</p>;

export default async function MoreReports({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ from?: string; to?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const qs = new URLSearchParams();
  if (sp.from && DATE.test(sp.from)) qs.set("from", sp.from);
  if (sp.to && DATE.test(sp.to)) qs.set("to", sp.to);
  const q = qs.toString();
  const get = <T,>(name: string) => authed<T>(`/tenants/${tenantId}/analytics/report/${name}?${q}`);
  const [cat, mar, cus, ref, rec, tax, ful, tur, sup, cos] = await Promise.all([
    get<Cat & { from: string; to: string; currency: string }>("by-category"), get<Margin>("margins"), get<Cust>("customers"), get<Ref>("refunds"), get<Rec>("reconciliation"),
    get<Tax>("tax"), get<Ful>("fulfilment"), get<Turn>("turnover"), get<Sup>("suppliers"), get<Costs>("costs"),
  ]);
  if (!cat.ok) {
    if (cat.status === 404 || cat.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{cat.message}</div></main>;
  }
  const c = cat.data;
  const money = (n: number | null | undefined) => (n === null || n === undefined ? na : formatMoney(n, c.currency));
  const csv = (kind: string) => <a href={`/dashboard/${tenantId}/reports/csv/${kind}${q ? `?${q}` : ""}`}>Download CSV</a>;

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/reports`}>← Reports</Link></p>
      <h1>More reports</h1>
      <p><PrintButton /></p>
      <form method="get" style={{ display: "flex", gap: ".5rem", alignItems: "center", flexWrap: "wrap", marginBottom: "1rem" }}>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" defaultValue={c.from} style={{ ...field, width: "auto", margin: 0 }} />
        <label htmlFor="to">To</label>
        <input id="to" name="to" type="date" defaultValue={c.to} style={{ ...field, width: "auto", margin: 0 }} />
        <button type="submit">Show</button>
      </form>
      <Note>Same basis as the main reports: an order counts on the day its payment was confirmed. "No data" means there was nothing to work it out from, not zero.</Note>

      <h2>Revenue by category</h2>
      <TableScroll label="Revenue by category">
        <table>
          <thead><tr><th scope="col">Category</th><th scope="col">Units</th><th scope="col">Revenue</th><th scope="col">Share</th></tr></thead>
          <tbody>{c.items.map((r) => <tr key={r.category}><td>{r.category}</td><td>{r.units}</td><td>{money(r.revenue_minor)}</td><td>{pct(r.share_pct)}</td></tr>)}</tbody>
        </table>
      </TableScroll>
      {c.items.length === 0 ? <p>No paid orders in this range.</p> : csv("by-category")}

      {mar.ok ? (<>
        <h2>Gross margin</h2>
        <Tiles>
          <Tile label="Margin" value={pct(mar.data.margin_pct)} note={`profit ${money(mar.data.profit_minor)}`} />
          <Tile label="Products with no cost price" value={String(mar.data.products_without_cost)} note="left out of the margin" />
        </Tiles>
        <Note>{mar.data.note}</Note>
        <TableScroll label="Margin by product">
          <table>
            <thead><tr><th scope="col">Product</th><th scope="col">Units</th><th scope="col">Revenue</th><th scope="col">Cost</th><th scope="col">Profit</th><th scope="col">Margin</th></tr></thead>
            <tbody>{mar.data.rows.map((r) => <tr key={r.name}><td>{r.name}</td><td>{r.units}</td><td>{money(r.revenue_minor)}</td><td>{money(r.cost_minor)}</td><td>{money(r.profit_minor)}</td><td>{pct(r.margin_pct)}</td></tr>)}</tbody>
          </table>
        </TableScroll>
        {csv("margins")}
      </>) : null}

      {cus.ok ? (<>
        <h2>Customers</h2>
        <Tiles>
          <Tile label="Customers" value={String(cus.data.customers)} note={`${cus.data.orders} paid orders`} />
          <Tile label="Repeat customers" value={pct(cus.data.repeat_rate_pct)} note={`${cus.data.repeat_customers} bought more than once`} />
          <Tile label="Average order" value={money(cus.data.average_order_minor)} />
          <Tile label="Lifetime value (estimate)" value={money(cus.data.lifetime_value_estimate_minor)} note="average order × orders per customer" />
        </Tiles>
        <Note>{cus.data.note}</Note>
        {cus.data.top_customers.length > 0 ? <ol>{cus.data.top_customers.map((t, n) => <li key={n}>{t.customer}: {money(t.spent_minor)} over {t.orders} order{t.orders === 1 ? "" : "s"}</li>)}</ol> : null}
      </>) : null}

      {ref.ok ? (<>
        <h2>Returns and refunds</h2>
        <Tiles>
          <Tile label="Refunded" value={money(ref.data.refunded_minor)} note={`${ref.data.refunds} refund${ref.data.refunds === 1 ? "" : "s"}`} />
          <Tile label="Refund rate" value={pct(ref.data.refund_rate_pct)} note={`of ${money(ref.data.sales_minor)} sales`} />
          <Tile label="Returns" value={`${ref.data.orders_return_requested} asked, ${ref.data.orders_returned} done`} />
          <Tile label="Cancelled orders" value={String(ref.data.orders_cancelled)} />
        </Tiles>
        <Note>{ref.data.note}</Note>
      </>) : null}

      {rec.ok ? (<>
        <h2>Payment reconciliation</h2>
        <div role="status" style={card}><strong>{rec.data.agrees ? "The money record agrees with the payments." : "Something does not match. Check the lines below against your M-Pesa statement."}</strong></div>
        <Tiles>
          <Tile label="Sales recorded" value={money(rec.data.ledger_sales_minor)} />
          <Tile label="Payments confirmed" value={money(rec.data.confirmed_payments_minor)} />
          <Tile label="Difference" value={money(rec.data.difference_minor)} />
          <Tile label="Waiting for a person" value={String(rec.data.needs_review_count)} note={money(rec.data.needs_review_minor)} />
        </Tiles>
        {rec.data.paid_orders_without_sale_entry.length > 0 ? <><h3>Paid orders with no sale in the money record</h3><ul>{rec.data.paid_orders_without_sale_entry.map((o) => <li key={o.order}>Order {o.order}: {money(o.total_minor)} ({o.status.replace(/_/g, " ")})</li>)}</ul></> : null}
        {rec.data.sale_entry_differs_from_order_total.length > 0 ? <><h3>Recorded amount differs from the order total</h3><ul>{rec.data.sale_entry_differs_from_order_total.map((o) => <li key={o.order}>Order {o.order}: order {money(o.order_total_minor)}, recorded {money(o.ledger_minor)}</li>)}</ul></> : null}
        <Note>{rec.data.note}</Note>
      </>) : null}

      {tax.ok ? (<>
        <h2>Tax summary</h2>
        <Tiles>
          <Tile label="Tax collected" value={money(tax.data.tax_collected_minor)} note={`${tax.data.orders} paid orders`} />
          <Tile label="Sales before tax" value={money(tax.data.taxable_sales_minor)} note="after discounts, without delivery" />
          <Tile label="Delivery fees" value={money(tax.data.delivery_fees_minor)} />
        </Tiles>
        <Note>{tax.data.note}</Note>
      </>) : null}

      {ful.ok ? (<>
        <h2>Fulfilment speed</h2>
        <Tiles>
          <Tile label="Paid to dispatched" value={hrs(ful.data.paid_to_dispatched.median_hours)} note={`median · slowest 1 in 10: ${hrs(ful.data.paid_to_dispatched.p90_hours)}`} />
          <Tile label="Dispatched to delivered" value={hrs(ful.data.dispatched_to_delivered.median_hours)} note={`median · slowest 1 in 10: ${hrs(ful.data.dispatched_to_delivered.p90_hours)}`} />
          <Tile label="Dispatched so far" value={pct(ful.data.dispatched_pct)} note={`of ${ful.data.orders_paid} paid orders`} />
          <Tile label="Delivered so far" value={pct(ful.data.delivered_pct)} />
        </Tiles>
      </>) : null}

      {tur.ok ? (<>
        <h2>Stock turnover</h2>
        <Tiles>
          <Tile label="Turnover" value={tur.data.overall.turnover === null ? na : `${tur.data.overall.turnover}×`} note="units sold ÷ stock now" />
          <Tile label="Days of cover" value={tur.data.overall.days_of_cover === null ? na : String(tur.data.overall.days_of_cover)} note="at this range's selling pace" />
        </Tiles>
        <Note>{tur.data.note}</Note>
        <TableScroll label="Stock turnover by product">
          <table>
            <thead><tr><th scope="col">Product</th><th scope="col">Sold</th><th scope="col">On hand</th><th scope="col">Turnover</th><th scope="col">Days of cover</th></tr></thead>
            <tbody>{tur.data.items.map((r) => <tr key={r.name}><td>{r.name}</td><td>{r.units_sold}</td><td>{r.on_hand}</td><td>{r.turnover ?? na}</td><td>{r.days_of_cover ?? na}</td></tr>)}</tbody>
          </table>
        </TableScroll>
        {csv("turnover")}
      </>) : null}

      {sup.ok ? (<>
        <h2>Supplier performance</h2>
        <Note>{sup.data.note}</Note>
        {sup.data.items.length === 0 ? <p>No purchase orders were created in this range.</p> : (<>
          <TableScroll label="Supplier performance">
            <table>
              <thead><tr><th scope="col">Supplier</th><th scope="col">Orders</th><th scope="col">Spend</th><th scope="col">On time</th><th scope="col">Received of ordered</th></tr></thead>
              <tbody>{sup.data.items.map((r) => <tr key={r.supplier}><td>{r.supplier}</td><td>{r.orders}</td><td>{money(r.spend_minor)}</td><td>{pct(r.on_time_pct)}{r.judged_for_timing ? ` (${r.judged_for_timing} judged)` : ""}</td><td>{pct(r.fill_rate_pct)}</td></tr>)}</tbody>
            </table>
          </TableScroll>
          {csv("suppliers")}
        </>)}
      </>) : null}

      {cos.ok ? (<>
        <h2>Subscription and AI costs</h2>
        <Tiles>
          <Tile label="Plan" value={cos.data.plan?.name ?? na} note={cos.data.plan ? `${cos.data.plan.status}${cos.data.plan.paid_until ? `, until ${new Date(cos.data.plan.paid_until).toLocaleDateString("en-KE")}` : ""}` : undefined} />
          <Tile label="Paid to the platform" value={money(cos.data.subscription_paid.amount_minor)} note={`${cos.data.subscription_paid.invoices} invoice${cos.data.subscription_paid.invoices === 1 ? "" : "s"} in this range`} />
          <Tile label="AI use" value={`${cos.data.ai.calls} calls`} note={`about US$${cos.data.ai.estimated_cost_usd}`} />
        </Tiles>
        {cos.data.ai.by_feature.length > 0 ? <ul>{cos.data.ai.by_feature.map((f) => <li key={f.feature}>{f.feature}: {f.calls} calls, about US${f.estimated_cost_usd}</li>)}</ul> : null}
        <Note>{cos.data.note}</Note>
      </>) : null}
    </main>
  );
}
