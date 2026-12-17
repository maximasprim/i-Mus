import Link from "next/link";
import { notFound } from "next/navigation";
import { createSupplier } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type PO = { id: string; number: number; status: string; supplier_name: string; total_cost_minor: number; currency: string; expected_date: string | null };
type Supplier = { id: string; name: string; phone: string | null; email: string | null; is_active: boolean };

export default async function Purchasing({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const [pos, sup] = await Promise.all([
    authed<{ items: PO[] }>(`/tenants/${tenantId}/purchase-orders?limit=50`),
    authed<{ items: Supplier[] }>(`/tenants/${tenantId}/suppliers`),
  ]);
  if (!pos.ok) {
    if (pos.status === 404 || pos.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{pos.message}</div></main>;
  }
  const suppliers = sup.ok ? sup.data.items : [];
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Purchasing</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Purchase orders</h2>
      <p>{suppliers.some((s) => s.is_active) ? <Link href={`/dashboard/${tenantId}/purchasing/new`}>New purchase order</Link> : "Add a supplier below to start a purchase order."}</p>
      {pos.data.items.length === 0 ? <p>No purchase orders yet.</p> : null}
      {pos.data.items.map((p) => (
        <div key={p.id} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem" }}>
          <div>
            <Link href={`/dashboard/${tenantId}/purchasing/${p.id}`}><strong>PO {p.number}</strong></Link> · {p.supplier_name}
            {p.expected_date ? <div style={{ color: "#555", fontSize: ".9rem" }}>Expected {new Date(p.expected_date).toLocaleDateString("en-KE")}</div> : null}
          </div>
          <div style={{ textAlign: "right" }}>{formatMoney(p.total_cost_minor, p.currency)}<div>{p.status.replace(/_/g, " ")}</div></div>
        </div>
      ))}

      <h2>Suppliers</h2>
      {suppliers.length === 0 ? <p>No suppliers yet.</p> : null}
      {suppliers.map((s) => (
        <div key={s.id} style={{ ...card, opacity: s.is_active ? 1 : 0.6 }}>
          <strong>{s.name}</strong>{s.is_active ? "" : " (switched off)"}
          <div style={{ color: "#555", fontSize: ".9rem" }}>{[s.phone, s.email].filter(Boolean).join(" · ")}</div>
        </div>
      ))}
      <form action={createSupplier} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="name">Supplier name</label>
        <input id="name" name="name" required maxLength={120} style={field} />
        <label htmlFor="phone">Phone (optional)</label>
        <input id="phone" name="phone" maxLength={30} style={field} />
        <label htmlFor="email">Email (optional)</label>
        <input id="email" name="email" type="email" maxLength={320} style={field} />
        <label htmlFor="notes">Notes (optional)</label>
        <textarea id="notes" name="notes" rows={2} maxLength={2000} style={field} />
        <button type="submit" style={button}>Add supplier</button>
      </form>
    </main>
  );
}
