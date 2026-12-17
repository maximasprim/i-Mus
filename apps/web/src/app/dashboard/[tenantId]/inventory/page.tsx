import Link from "next/link";
import { notFound } from "next/navigation";
import { adjustStock } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Balance = { product_id: string; variant_id: string | null; variant_label: string | null; product_name: string; warehouse_name: string; on_hand: number; reserved: number; available: number };
type Product = { id: string; name: string; status: string };

export default async function Inventory({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const [inv, prods] = await Promise.all([
    authed<{ items: Balance[] }>(`/tenants/${tenantId}/inventory?limit=200`),
    authed<{ items: Product[] }>(`/tenants/${tenantId}/products?limit=100`),
  ]);
  if (!inv.ok) {
    if (inv.status === 404 || inv.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{inv.message}</div></main>;
  }
  const products = prods.ok ? prods.data.items.filter((p) => p.status !== "archived") : [];

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Inventory</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <p style={{ color: "#555" }}>A product is only limited by stock after its first stock entry. Products with no entry can always be ordered.</p>

      {inv.data.items.length === 0 ? <p>No stock recorded yet.</p> : null}
      {inv.data.items.map((b) => (
        <div key={`${b.product_id}-${b.variant_id ?? ""}-${b.warehouse_name}`} style={{ ...card, display: "flex", justifyContent: "space-between" }}>
          <div><strong>{b.product_name}</strong>{b.variant_label ? ` — ${b.variant_label}` : ""} <span style={{ color: "#555" }}>({b.warehouse_name})</span></div>
          <div>{b.available} available · {b.reserved} held for orders · {b.on_hand} on hand</div>
        </div>
      ))}

      <h2>Add or remove stock</h2>
      <form action={adjustStock} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="product_id">Product</label>
        <select id="product_id" name="product_id" required style={field}>
          {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <label htmlFor="direction">Change</label>
        <select id="direction" name="direction" style={field}>
          <option value="add">Add units (restock, count correction)</option>
          <option value="remove">Remove units (damage, loss, count correction)</option>
        </select>
        <label htmlFor="quantity">Units</label>
        <input id="quantity" name="quantity" type="number" min={1} max={1000000} required style={field} />
        <label htmlFor="reason">Reason (optional)</label>
        <input id="reason" name="reason" maxLength={200} style={field} />
        <button type="submit" style={button}>Save stock change</button>
      </form>
    </main>
  );
}
