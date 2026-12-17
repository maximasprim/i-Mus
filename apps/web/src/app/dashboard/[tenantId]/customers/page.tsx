import Link from "next/link";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, field, page } from "@/lib/ui";

type Row = { id: string; name: string; phone: string; email: string | null; tags: string[]; orders: number; spent_minor: number; segment: string; last_order_at: string | null };
type CustomerList = { items: Row[]; total: number; limit: number; offset: number };
const PAGE_SIZE = 25;
const SEGMENT_HELP: Record<string, string> = {
  prospect: "has not paid for an order yet", new: "one paid order", repeat: "two or more paid orders", lapsed: "no paid order in the last 90 days",
};

export default async function Customers({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ q?: string; offset?: string }> }) {
  const { tenantId } = await params;
  const { q, offset } = await searchParams;
  const start = Math.max(0, Number.parseInt(offset ?? "0", 10) || 0);
  const term = (q ?? "").trim().slice(0, 80);
  const r = await authed<CustomerList>(`/tenants/${tenantId}/customers?limit=${PAGE_SIZE}&offset=${start}${term ? `&q=${encodeURIComponent(term)}` : ""}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { items, total } = r.data;
  const qs = (o: number) => `?${term ? `q=${encodeURIComponent(term)}&` : ""}offset=${o}`;

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Customers</h1>
      <p>Shoppers appear here after their first order, matched by phone number. Spend counts paid orders only.</p>
      <form method="get" style={{ display: "flex", gap: ".5rem", alignItems: "center", marginBottom: "1rem" }}>
        <label htmlFor="q">Search</label>
        <input id="q" name="q" defaultValue={term} maxLength={80} placeholder="Name, phone or email" style={{ ...field, width: "auto", margin: 0 }} />
        <button type="submit">Search</button>
      </form>
      {items.length === 0 ? <p>{term ? "No customers match." : "No customers yet."}</p> : null}
      {items.map((c) => (
        <div key={c.id} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem" }}>
          <div>
            <Link href={`/dashboard/${tenantId}/customers/${c.id}`}><strong>{c.name || c.phone}</strong></Link>
            <div>{c.phone}{c.email ? ` · ${c.email}` : ""}</div>
            {c.tags.length > 0 ? <div style={{ color: "#555", fontSize: ".9rem" }}>{c.tags.join(", ")}</div> : null}
          </div>
          <div style={{ textAlign: "right" }}>
            <div>{formatMoney(c.spent_minor, "KES")} · {c.orders} paid</div>
            <div title={SEGMENT_HELP[c.segment]}>{c.segment}</div>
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
