import Link from "next/link";
import { notFound } from "next/navigation";
import { receivePurchaseOrder, transitionPurchaseOrder } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Line = { id: string; name: string; variant_label: string | null; quantity: number; received: number; unit_cost_minor: number };
type PO = {
  id: string; number: number; status: string; supplier_name: string; currency: string; total_cost_minor: number;
  expected_date: string | null; notes: string; lines: Line[];
};

export default async function PurchaseOrderPage({
  params, searchParams,
}: { params: Promise<{ tenantId: string; poId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId, poId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<PO>(`/tenants/${tenantId}/purchase-orders/${poId}`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 422 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const po = r.data;
  const can = (to: string) => (po.status === "draft" && (to === "ordered" || to === "cancelled")) || (po.status === "ordered" && to === "cancelled") || (po.status === "partially_received" && to === "closed");
  const receiving = po.status === "ordered" || po.status === "partially_received";
  const move = (to: string, label: string) => can(to) ? (
    <form action={transitionPurchaseOrder} style={{ display: "inline" }}>
      <input type="hidden" name="tenant_id" value={tenantId} />
      <input type="hidden" name="po_id" value={po.id} />
      <input type="hidden" name="to" value={to} />
      <button type="submit" style={to === "cancelled" ? buttonQuiet : button}>{label}</button>{" "}
    </form>
  ) : null;

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/purchasing`}>← Purchasing</Link></p>
      <h1>Purchase order {po.number}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <p>{po.supplier_name} · {po.status.replace(/_/g, " ")} · {formatMoney(po.total_cost_minor, po.currency)}
        {po.expected_date ? ` · expected ${new Date(po.expected_date).toLocaleDateString("en-KE")}` : ""}</p>
      {po.notes ? <p style={{ color: "#555" }}>{po.notes}</p> : null}
      <p>{move("ordered", "Mark as ordered")}{move("closed", "Close (no more deliveries)")}{move("cancelled", "Cancel")}</p>

      <form action={receivePurchaseOrder}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="po_id" value={po.id} />
        {po.lines.map((l) => (
          <div key={l.id} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center", flexWrap: "wrap" }}>
            <div>
              <strong>{l.name}</strong>{l.variant_label ? ` — ${l.variant_label}` : ""}
              <div style={{ color: "#555", fontSize: ".9rem" }}>{formatMoney(l.unit_cost_minor, po.currency)} each · {l.received} of {l.quantity} received</div>
            </div>
            {receiving && l.received < l.quantity ? (
              <input name={`recv_${l.id}`} type="number" min={0} max={l.quantity - l.received} placeholder={`Arrived (up to ${l.quantity - l.received})`} aria-label={`Units of ${l.name} that arrived`} style={{ ...field, width: "12rem", margin: 0 }} />
            ) : null}
          </div>
        ))}
        {receiving ? <button type="submit" style={button}>Add arrived stock to inventory</button> : null}
      </form>
    </main>
  );
}
