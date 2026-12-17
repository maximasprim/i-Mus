import Link from "next/link";
import { notFound } from "next/navigation";
import { createPromotion, setPromotionActive } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Promo = {
  id: string; code: string; kind: "percent" | "fixed"; value: number; min_subtotal_minor: number; max_uses: number | null;
  per_customer_limit: number | null; times_used: number; is_active: boolean; ends_at: string | null;
};

const describe = (p: Promo): string => (p.kind === "percent" ? `${p.value / 100}% off` : `${formatMoney(p.value, "KES")} off`);

export default async function Promotions({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<{ items: Promo[] }>(`/tenants/${tenantId}/promotions`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Discount codes</h1>
      <p>Shoppers type a code at checkout. Discounts are rounded down to a whole shilling, tax is worked out after the discount, and a cancelled order gives its use back.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {r.data.items.length === 0 ? <p>No codes yet.</p> : null}
      {r.data.items.map((p) => (
        <div key={p.id} style={{ ...card, opacity: p.is_active ? 1 : 0.6, display: "flex", justifyContent: "space-between", gap: "1rem", flexWrap: "wrap" }}>
          <div>
            <strong>{p.code}</strong> · {describe(p)}
            <div style={{ color: "#555", fontSize: ".9rem" }}>
              Used {p.times_used}{p.max_uses ? ` of ${p.max_uses}` : ""} times
              {p.min_subtotal_minor ? ` · minimum spend ${formatMoney(p.min_subtotal_minor, "KES")}` : ""}
              {p.per_customer_limit ? ` · ${p.per_customer_limit} per phone number` : ""}
              {p.ends_at ? ` · ends ${new Date(p.ends_at).toLocaleDateString("en-KE")}` : ""}
              {p.is_active ? "" : " · switched off"}
            </div>
          </div>
          <form action={setPromotionActive}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="promotion_id" value={p.id} />
            <input type="hidden" name="active" value={p.is_active ? "0" : "1"} />
            <button type="submit" style={buttonQuiet}>{p.is_active ? "Switch off" : "Switch on"}</button>
          </form>
        </div>
      ))}

      <h2>New code</h2>
      <form action={createPromotion} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="code">Code (3–30 letters or numbers; shoppers can type it in any case)</label>
        <input id="code" name="code" required maxLength={30} style={field} />
        <label htmlFor="kind">Type</label>
        <select id="kind" name="kind" defaultValue="percent" style={field}>
          <option value="percent">Percent off</option>
          <option value="fixed">Fixed amount off (KES)</option>
        </select>
        <label htmlFor="value">Value (e.g. 10 for 10%, or 200 for KES 200)</label>
        <input id="value" name="value" required inputMode="decimal" style={field} />
        <label htmlFor="min_subtotal">Minimum spend in KES (optional)</label>
        <input id="min_subtotal" name="min_subtotal" inputMode="decimal" style={field} />
        <label htmlFor="max_uses">Total uses allowed (optional)</label>
        <input id="max_uses" name="max_uses" inputMode="numeric" style={field} />
        <label htmlFor="per_customer_limit">Uses per phone number (optional)</label>
        <input id="per_customer_limit" name="per_customer_limit" inputMode="numeric" style={field} />
        <label htmlFor="ends_at">Last day it works (optional)</label>
        <input id="ends_at" name="ends_at" type="date" style={field} />
        <button type="submit" style={button}>Create code</button>
      </form>
    </main>
  );
}
