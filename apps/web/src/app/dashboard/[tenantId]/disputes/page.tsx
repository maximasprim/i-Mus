import Link from "next/link";
import { notFound } from "next/navigation";
import { resolveDispute } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type D = { id: string; order_number: number | null; vendor: string | null; reason_label: string; message: string; status: string; seller_reply: string | null; resolution_note: string | null; created_at: string };

export default async function Disputes({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<{ disputes: D[] }>(`/tenants/${tenantId}/disputes`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const open = (d: D) => d.status === "open" || d.status === "seller_replied";
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Order problems</h1>
      <p>Reports from shoppers. Deciding to refund only records your decision and tells the shopper; to return the money, use the order&apos;s refund screen.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {r.data.disputes.length === 0 ? <p>No reports.</p> : r.data.disputes.map((d) => (
        <section key={d.id} style={card}>
          <h2 style={{ fontSize: "1.1rem" }}>Order #{d.order_number}: {d.reason_label} <small>({d.status.replace("_", " ")})</small></h2>
          <p>{d.message}</p>
          {d.vendor ? <p style={{ color: "#555" }}>Seller: {d.vendor}{d.seller_reply ? `. Their reply: ${d.seller_reply}` : ". No reply yet."}</p> : null}
          {d.resolution_note ? <p>Decision: {d.resolution_note}</p> : null}
          {open(d) ? (
            <form action={resolveDispute}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="dispute_id" value={d.id} />
              <label htmlFor={`n-${d.id}`}>Note to the shopper</label>
              <input id={`n-${d.id}`} name="note" required minLength={3} maxLength={500} style={field} />
              <button type="submit" name="outcome" value="refund" style={button}>Decide: refund</button>{" "}
              <button type="submit" name="outcome" value="no_action" style={button}>Decide: no refund</button>
            </form>
          ) : null}
        </section>
      ))}
    </main>
  );
}
