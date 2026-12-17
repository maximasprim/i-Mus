import Link from "next/link";
import { notFound } from "next/navigation";
import { createShippingZone, deleteShippingZone, setShippingZoneActive } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { KENYA_COUNTIES } from "@/lib/counties";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Zone = { id: string; name: string; counties: string[]; fee_minor: number; free_over_minor: number | null; min_days: number; max_days: number; is_active: boolean };

export default async function Shipping({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const zones = await authed<Zone[]>(`/tenants/${tenantId}/shipping-zones`);
  if (!zones.ok) {
    if (zones.status === 404 || zones.status === 422) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{zones.message}</div></main>;
  }
  const taken = new Set(zones.data.filter((z) => z.is_active).flatMap((z) => z.counties));

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Shipping</h1>
      <p>
        Group counties into zones with one delivery price each. Once you add a zone, shoppers can only choose delivery to counties you serve, and the
        flat fee from your store details is no longer used. Pick-up is always available.
      </p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      {zones.data.length === 0 ? <p>No zones yet: delivery uses your flat fee.</p> : null}
      {zones.data.map((z) => (
        <div key={z.id} style={card}>
          <strong>{z.name}</strong> {z.is_active ? "" : "(switched off)"} · {formatMoney(z.fee_minor, "KES")}
          {z.free_over_minor ? ` · free over ${formatMoney(z.free_over_minor, "KES")}` : ""} · {z.min_days}–{z.max_days} days
          <div style={{ color: "#555" }}>{z.counties.join(", ")}</div>
          <form action={setShippingZoneActive} style={{ display: "inline" }}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="zone_id" value={z.id} />
            <input type="hidden" name="active" value={z.is_active ? "0" : "1"} />
            <button type="submit" style={buttonQuiet}>{z.is_active ? "Switch off" : "Switch on"}</button>
          </form>{" "}
          <form action={deleteShippingZone} style={{ display: "inline" }}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="zone_id" value={z.id} />
            <button type="submit" style={buttonQuiet} aria-label={`Delete ${z.name}`}>Delete</button>
          </form>
        </div>
      ))}

      <h2>Add a zone</h2>
      <form action={createShippingZone} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="name">Zone name</label>
        <input id="name" name="name" required maxLength={80} placeholder="e.g. Nairobi and around" style={field} />
        <label htmlFor="counties">Counties (hold Ctrl or Cmd to choose several; counties already in another zone are greyed out)</label>
        <select id="counties" name="counties" multiple required size={10} style={field}>
          {KENYA_COUNTIES.map((c) => <option key={c} value={c} disabled={taken.has(c)}>{c}</option>)}
        </select>
        <label htmlFor="fee">Delivery fee (KES)</label>
        <input id="fee" name="fee" inputMode="decimal" required placeholder="200" style={field} />
        <label htmlFor="free_over">Free delivery when goods cost at least (KES, optional)</label>
        <input id="free_over" name="free_over" inputMode="decimal" placeholder="5,000" style={field} />
        <label htmlFor="min_days">Fastest delivery (days)</label>
        <input id="min_days" name="min_days" type="number" min={0} max={60} defaultValue={1} style={field} />
        <label htmlFor="max_days">Slowest delivery (days)</label>
        <input id="max_days" name="max_days" type="number" min={0} max={60} defaultValue={3} style={field} />
        <button type="submit" style={button}>Add zone</button>
      </form>
    </main>
  );
}
