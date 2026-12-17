import Link from "next/link";
import { notFound } from "next/navigation";
import { saveRetention } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export default async function Privacy({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const sp = await searchParams;
  const r = await authed<{ pii_retention_months: number; min_months: number; max_months: number }>(`/tenants/${tenantId}/privacy`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Customer data and privacy</h1>
      <p>Only the owner of the shop sees this page.</p>
      {sp.error ? <div role="alert" style={errorBox}>{sp.error}</div> : null}
      {sp.saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <h2>Download everything</h2>
      <div style={card}>
        <p>A zip of spreadsheets with your customers, orders, order lines, payments and products. Money is in cents. Passwords and secrets are never included.</p>
        <p><a href={`/dashboard/${tenantId}/data/shop`}>Download shop data (.zip)</a></p>
      </div>

      <h2>Keeping customer details</h2>
      <form action={saveRetention} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="months">Remove customer names, phone numbers, emails and delivery addresses from finished orders after this many months ({d.min_months} to {d.max_months}; 0 = never, until you erase someone by hand)</label>
        <input id="months" name="pii_retention_months" type="number" min={0} max={d.max_months} defaultValue={d.pii_retention_months} required style={{ ...field, width: "8rem" }} />
        <p style={{ color: "#555" }}>Order numbers, items, totals and payment records are always kept, because you need them for your accounts and tax. Orders still in progress are never touched. This cannot be undone.</p>
        <p style={{ color: "#555" }}><strong>How long you must keep sales records is set by Kenyan tax and company law (often several years). Ask your accountant or lawyer before choosing a short period. We cannot tell you what applies to you.</strong></p>
        <button type="submit" style={button}>Save</button>
      </form>

      <h2>A customer asks what you hold about them, or asks to be erased</h2>
      <div style={card}>
        <p>Open the customer in <Link href={`/dashboard/${tenantId}/customers`}>Customers</Link>. There you can download everything held about them, or erase their personal details once their orders are finished.</p>
      </div>
    </main>
  );
}
