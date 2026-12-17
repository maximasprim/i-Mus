import Link from "next/link";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, field, page } from "@/lib/ui";

type Row = { id: string; number: number; status: string; customer_name: string; customer_phone: string; currency: string; total_minor: number; created_at: string };
type OrderList = { items: Row[]; total: number; limit: number; offset: number };
const PAGE_SIZE = 25;
const STATUSES = ["pending_payment", "payment_processing", "paid", "confirmed", "processing", "ready_for_dispatch", "dispatched", "delivered", "cancelled", "return_requested", "returned", "refund_pending", "partially_refunded", "refunded"];

export default async function Orders({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ status?: string; offset?: string }> }) {
  const { tenantId } = await params;
  const { status, offset } = await searchParams;
  const start = Math.max(0, Number.parseInt(offset ?? "0", 10) || 0);
  const filter = status && STATUSES.includes(status) ? status : "";
  const r = await authed<OrderList>(`/tenants/${tenantId}/orders?limit=${PAGE_SIZE}&offset=${start}${filter ? `&status=${filter}` : ""}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { items, total } = r.data;
  const qs = (o: number) => `?${filter ? `status=${filter}&` : ""}offset=${o}`;

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Orders</h1>
      <form method="get" style={{ display: "flex", gap: ".5rem", alignItems: "center", marginBottom: "1rem" }}>
        <label htmlFor="status">Show</label>
        <select id="status" name="status" defaultValue={filter} style={{ ...field, width: "auto", margin: 0 }}>
          <option value="">All orders</option>
          {STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}
        </select>
        <button type="submit">Filter</button>
      </form>
      {items.length === 0 ? <p>No orders {filter ? "with this status" : "yet"}.</p> : null}
      {items.map((o) => (
        <div key={o.id} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem" }}>
          <div>
            <Link href={`/dashboard/${tenantId}/orders/${o.id}`}><strong>Order {o.number}</strong></Link>
            <div>{o.customer_name} · {o.customer_phone}</div>
            <div style={{ color: "#555", fontSize: ".9rem" }}>{new Date(o.created_at).toLocaleString("en-KE")}</div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div>{formatMoney(o.total_minor, o.currency)}</div>
            <div>{o.status.replace(/_/g, " ")}</div>
          </div>
        </div>
      ))}
      {total > PAGE_SIZE ? (
        <p>
          {start > 0 ? <Link href={qs(Math.max(0, start - PAGE_SIZE))}>← Newer</Link> : null}
          {start > 0 && start + PAGE_SIZE < total ? " · " : null}
          {start + PAGE_SIZE < total ? <Link href={qs(start + PAGE_SIZE)}>Older →</Link> : null}
          {` (${start + 1}–${Math.min(start + PAGE_SIZE, total)} of ${total})`}
        </p>
      ) : null}
    </main>
  );
}
