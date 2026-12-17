import Link from "next/link";
import { notFound } from "next/navigation";
import { createPurchaseOrder } from "@/app/actions";
import { type Product } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, page } from "@/lib/ui";

type Supplier = { id: string; name: string; is_active: boolean };
const LINES = 8;

export default async function NewPurchaseOrder({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string }> }) {
  const { tenantId } = await params;
  const { error } = await searchParams;
  const [sup, prods] = await Promise.all([
    authed<{ items: Supplier[] }>(`/tenants/${tenantId}/suppliers`),
    authed<{ items: (Product & { status: string })[] }>(`/tenants/${tenantId}/products?limit=100`),
  ]);
  if (!sup.ok) {
    if (sup.status === 404 || sup.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{sup.message}</div></main>;
  }
  const suppliers = sup.data.items.filter((s) => s.is_active);
  // One choice per buyable thing: a plain product, or each size/colour of a product that has them.
  const choices = (prods.ok ? prods.data.items : []).filter((p) => p.status !== "archived").flatMap((p) =>
    (p.variants ?? []).length > 0 ? p.variants!.map((v) => ({ value: `${p.id}:${v.id}`, label: `${p.name} — ${v.label}` })) : [{ value: p.id, label: p.name }],
  );
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/purchasing`}>← Purchasing</Link></p>
      <h1>New purchase order</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={createPurchaseOrder} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="supplier_id">Supplier</label>
        <select id="supplier_id" name="supplier_id" required defaultValue="" style={field}>
          <option value="" disabled>Choose…</option>
          {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <label htmlFor="expected_date">Expected delivery (optional)</label>
        <input id="expected_date" name="expected_date" type="date" style={field} />
        <h2>Items</h2>
        <p style={{ color: "#555" }}>Fill in as many lines as you need (up to {LINES}). Costs are per unit, in KES.</p>
        {Array.from({ length: LINES }, (_, k) => k + 1).map((i) => (
          <div key={i} style={{ display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
            <select name={`item_${i}`} defaultValue="" aria-label={`Item ${i}`} style={{ ...field, flex: "2 1 14rem" }}>
              <option value="">—</option>
              {choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
            <input name={`qty_${i}`} inputMode="numeric" placeholder="Quantity" aria-label={`Quantity ${i}`} style={{ ...field, flex: "1 1 6rem" }} />
            <input name={`cost_${i}`} inputMode="decimal" placeholder="Unit cost" aria-label={`Unit cost ${i}`} style={{ ...field, flex: "1 1 6rem" }} />
          </div>
        ))}
        <label htmlFor="notes">Notes (optional)</label>
        <textarea id="notes" name="notes" rows={2} maxLength={2000} style={field} />
        <button type="submit" style={button}>Save as draft</button>
      </form>
    </main>
  );
}
