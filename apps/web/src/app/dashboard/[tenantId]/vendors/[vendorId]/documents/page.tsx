import Link from "next/link";
import { notFound } from "next/navigation";
import { reviewSellerDocument } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

type Doc = { id: string; kind_label: string; filename: string; status: string; review_note: string; created_at: string };
type Data = { verified: boolean; missing_labels: string[]; documents: Doc[] };

export default async function Documents({ params, searchParams }: { params: Promise<{ tenantId: string; vendorId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId, vendorId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/vendors/${vendorId}/documents`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/vendors`}>← Marketplace sellers</Link></p>
      <h1>Seller documents</h1>
      <p>{d.verified ? <strong>Verified: every required document is accepted.</strong> : <>Not verified yet. Still needed: {d.missing_labels.join(", ")}.</>}</p>
      <p style={{ color: "#555" }}>These files are private. Each time you open one, it is recorded in the audit log.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {d.documents.length === 0 ? <p>The seller has not uploaded anything.</p> : d.documents.map((x) => (
        <section key={x.id} style={card}>
          <strong>{x.kind_label}</strong> · {x.filename} · {x.status} · <a href={`/dashboard/${tenantId}/vendors/${vendorId}/documents/${x.id}`}>Open file</a>
          {x.review_note ? <div style={{ color: "#555" }}>Note: {x.review_note}</div> : null}
          {x.status === "pending" ? (
            <form action={reviewSellerDocument} style={{ marginTop: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="vendor_id" value={vendorId} />
              <input type="hidden" name="document_id" value={x.id} />
              <label htmlFor={`n-${x.id}`}>Note (required if you reject)</label>
              <input id={`n-${x.id}`} name="note" maxLength={300} style={field} />
              <button type="submit" name="decision" value="accept" style={button}>Accept</button>{" "}
              <button type="submit" name="decision" value="reject" style={button}>Reject</button>
            </form>
          ) : null}
        </section>
      ))}
    </main>
  );
}
