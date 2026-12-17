import Link from "next/link";
import { notFound } from "next/navigation";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, page } from "@/lib/ui";

type Part = { id: string; order_number: number; order_status: string; vendor: string; status: string; units: number; gross_minor: number; note: string; lines: { name: string; quantity: number }[] };

export default async function VendorOrders({ params }: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await params;
  const r = await authed<{ orders: Part[] }>(`/tenants/${tenantId}/vendor-orders`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/vendors`}>← Marketplace sellers</Link></p>
      <h1>Seller orders</h1>
      <p>Each customer order is split into one part per seller. Sellers accept, pack, ship and deliver their own part; payment and refunds stay with the shop.</p>
      {r.data.orders.length === 0 ? <p>No seller orders yet.</p> : r.data.orders.map((p) => (
        <section key={p.id} style={card}>
          <strong>Order #{p.order_number}</strong> · {p.vendor} · <strong>{p.status}</strong> (order is {p.order_status.replace("_", " ")})
          <div>{p.lines.map((l) => `${l.quantity} × ${l.name}`).join(", ")} · {formatMoney(p.gross_minor, "KES")}</div>
          {p.note ? <div style={{ color: "#555" }}>Seller note: {p.note}</div> : null}
        </section>
      ))}
    </main>
  );
}
