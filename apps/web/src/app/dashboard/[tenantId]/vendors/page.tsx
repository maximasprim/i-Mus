import Link from "next/link";
import { notFound } from "next/navigation";
import { decideVendor, linkSellerLogin, setVendorCommission, setVendorPolicy, unlinkSellerLogin } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Vendor = {
  id: string; name: string; slug: string; description: string; status: string; contact_email: string; contact_phone: string | null;
  commission_bps: number; has_login?: boolean; verified?: boolean; documents_pending?: number; decision_note: string; created_at: string;
};
type Data = { enabled: boolean; default_commission_bps: number; max_commission_bps: number; vendors: Vendor[] };

const NEXT: Record<string, { decision: string; label: string }[]> = {
  applied: [{ decision: "approve", label: "Approve" }, { decision: "reject", label: "Reject" }],
  approved: [{ decision: "suspend", label: "Suspend" }],
  suspended: [{ decision: "reactivate", label: "Reactivate" }],
  rejected: [],
};
const pct = (bps: number) => `${(bps / 100).toFixed(2).replace(/\.?0+$/, "")}%`;

export default async function Vendors({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/vendors`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  const pol = d.enabled ? await authed<{ require_verified_sellers: boolean }>(`/tenants/${tenantId}/vendors/policy`) : null;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Marketplace sellers</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {!d.enabled ? <div role="alert" style={errorBox}>Your plan does not include the marketplace. Existing sellers are kept but nothing here can be changed.</div> : (
        <p style={{ color: "#555" }}>
          Sellers apply on your shop at <code>/sell</code>. Commission is recorded for each seller (default {pct(d.default_commission_bps)}, at most {pct(d.max_commission_bps)}); you pay sellers yourself and record it under payouts.
          Assign a product to an approved seller from the product&apos;s settings.
        </p>
      )}
      {pol?.ok ? (
        <form action={setVendorPolicy} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <label><input type="checkbox" name="require_verified_sellers" defaultChecked={pol.data.require_verified_sellers} /> Require verified sellers: do not publish a seller&apos;s products or record their payouts until an identity document and a business registration have been accepted</label>{" "}
          <button type="submit" style={button}>Save</button>
        </form>
      ) : null}
      {d.vendors.length === 0 ? <p>No sellers yet.</p> : null}
      {d.vendors.map((v) => (
        <div key={v.id} style={card}>
          <strong>{v.name}</strong> · {v.status} · commission {pct(v.commission_bps)}
          <div style={{ color: "#555" }}>{v.contact_email}{v.contact_phone ? ` · ${v.contact_phone}` : ""} · applied {new Date(v.created_at).toLocaleDateString("en-KE")}</div>
          {v.description ? <p>{v.description}</p> : null}
          <div><Link href={`/dashboard/${tenantId}/vendors/${v.id}/documents`}>Documents</Link>: {v.verified ? "verified" : "not verified"}{v.documents_pending ? ` · ${v.documents_pending} waiting for review` : ""}</div>
          {v.decision_note ? <div style={{ color: "#555" }}>Note: {v.decision_note}</div> : null}
          {d.enabled && (NEXT[v.status] ?? []).length > 0 ? (
            <form action={decideVendor} style={{ marginTop: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="vendor_id" value={v.id} />
              <label htmlFor={`c-${v.id}`}>Commission % (optional)</label>
              <input id={`c-${v.id}`} name="commission_percent" inputMode="decimal" style={field} />
              <label htmlFor={`n-${v.id}`}>Note (optional)</label>
              <input id={`n-${v.id}`} name="note" maxLength={300} style={field} />
              {(NEXT[v.status] ?? []).map((n) => <button key={n.decision} type="submit" name="decision" value={n.decision} style={button}>{n.label}</button>)}
            </form>
          ) : null}
          {d.enabled && v.status === "approved" ? (
            v.has_login ? (
              <form action={unlinkSellerLogin} style={{ marginTop: ".5rem" }}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="vendor_id" value={v.id} />
                <span>This seller has a login. </span>
                <button type="submit" style={buttonQuiet}>Remove login</button>
              </form>
            ) : (
              <form action={linkSellerLogin} style={{ marginTop: ".5rem" }}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="vendor_id" value={v.id} />
                <label htmlFor={`l-${v.id}`}>Give this seller a login (the email they signed up with)</label>
                <input id={`l-${v.id}`} name="email" type="email" required style={field} />
                <button type="submit" style={button}>Give login</button>
              </form>
            )
          ) : null}
          {d.enabled && v.status === "approved" ? (
            <form action={setVendorCommission} style={{ marginTop: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="vendor_id" value={v.id} />
              <label htmlFor={`cc-${v.id}`}>Change commission %</label>
              <input id={`cc-${v.id}`} name="commission_percent" inputMode="decimal" required style={field} />
              <button type="submit" style={button}>Save commission</button>
            </form>
          ) : null}
        </div>
      ))}
    </main>
  );
}
