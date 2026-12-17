import Link from "next/link";
import { notFound } from "next/navigation";
import { reviewRiskFlag } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Flag = { rule: string; subject_key: string; title: string; why: string; check: string; count: number; status: "open" | "watching" | "confirmed"; note: string };
type Flags = { items: Flag[]; about: string; automatic_actions: boolean };

const LABEL = { open: "Needs a look", watching: "Watching", confirmed: "Confirmed problem" } as const;

export default async function Risk({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Flags>(`/tenants/${tenantId}/risk/flags`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Risk checks</h1>
      <p>{r.data.about} Nothing here blocks a customer, cancels an order or moves money: you decide what to do.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {r.data.items.length === 0 ? <p>Nothing to look at right now.</p> : r.data.items.map((f) => (
        <form key={f.subject_key} action={reviewRiskFlag} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="subject_key" value={f.subject_key} />
          <p style={{ margin: 0, color: "#555" }}>{LABEL[f.status]}</p>
          <h2 style={{ marginTop: ".25rem" }}>{f.title}</h2>
          <p><strong>Why:</strong> {f.why}</p>
          <p><strong>What to check:</strong> {f.check}</p>
          {f.note ? <p><strong>Your note:</strong> {f.note}</p> : null}
          <label htmlFor={`n-${f.subject_key}`}>Note (optional)</label>
          <input id={`n-${f.subject_key}`} name="note" maxLength={300} defaultValue={f.note} style={field} />
          <button type="submit" name="status" value="dismissed" style={buttonQuiet}>Looks fine, hide it</button>{" "}
          <button type="submit" name="status" value="watching" style={buttonQuiet}>Keep watching</button>{" "}
          <button type="submit" name="status" value="confirmed" style={button}>Confirmed problem</button>
        </form>
      ))}
      <p style={{ color: "#555", fontSize: ".9rem" }}>A hidden flag comes back if it gets worse (for example another failed payment).</p>
    </main>
  );
}
