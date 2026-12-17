import Link from "next/link";
import { notFound } from "next/navigation";
import { decideCopilotAction, proposeCopilotAction, suggestCopilotAction } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";
import CopilotBox from "./copilot-box";

type Tools = { tools: { name: string; about: string }[]; can_write: boolean };

type Pending = { id: string; action: string; preview: { summary: string; before: Record<string, unknown>; after: Record<string, unknown> }; expires_at: string };

export default async function Copilot({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string; proposed?: string }> }) {
  const { tenantId } = await params;
  const { error, saved, proposed } = await searchParams;
  const [t, acts, prods] = await Promise.all([
    authed<Tools>(`/tenants/${tenantId}/ai/copilot/tools`),
    authed<{ pending: Pending[] }>(`/tenants/${tenantId}/ai/copilot/actions`),
    authed<{ items: { id: string; name: string; status: string }[] }>(`/tenants/${tenantId}/products?limit=100`),
  ]);
  const pending = acts.ok ? acts.data.pending : [];
  const products = prods.ok ? prods.data.items.filter((p) => p.status !== "archived") : [];
  if (!t.ok) {
    if (t.status === 404 || t.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{t.message}</div></main>;
  }
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Commerce Copilot</h1>
      <p>Ask in plain words. Lookups only read your shop&apos;s own reports. Figures always come from your data, never from the AI. Changes happen only in the section below, after you confirm.</p>
      <CopilotBox tenantId={tenantId} />
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>{saved === "cancel" ? "Cancelled. Nothing was changed." : "Done. The change was made."}</div> : null}
      {proposed ? <div role="status" style={okBox}>Proposal ready below. Nothing has changed yet.</div> : null}

      <h2>Make a change</h2>
      <p>Pick what you want, or describe it in plain words and let the AI draft the proposal. Either way you see exactly what would change and must confirm. The AI never makes a change itself.</p>
      <form action={suggestCopilotAction} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="request">Describe the change (for example: add 20 units to Tomatoes, or hide Old Stock Shirt)</label>
        <input id="request" name="request" required minLength={3} maxLength={300} style={field} />
        <button type="submit" style={button}>Draft a proposal with AI</button>
      </form>
      {pending.map((a) => (
        <form key={a.id} action={decideCopilotAction} style={card}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="action_id" value={a.id} />
          <strong>{a.preview.summary}</strong>
          <div style={{ color: "#555" }}>Now: {JSON.stringify(a.preview.before)} → After: {JSON.stringify(a.preview.after)}. Expires {new Date(a.expires_at).toLocaleTimeString("en-KE")}.</div>
          <button type="submit" name="decision" value="confirm" style={button}>Confirm change</button>{" "}
          <button type="submit" name="decision" value="cancel" style={button}>Cancel</button>
        </form>
      ))}
      <form action={proposeCopilotAction} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="kind" value="adjust_stock" />
        <strong>Change stock</strong>
        <label htmlFor="sp">Product</label>
        <select id="sp" name="product_id" required style={field}>{products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <label htmlFor="sd">Direction</label>
        <select id="sd" name="direction" style={field}><option value="add">Add units</option><option value="remove">Remove units</option></select>
        <label htmlFor="sq">Units</label>
        <input id="sq" name="quantity" type="number" min={1} required style={field} />
        <label htmlFor="sr">Reason (optional)</label>
        <input id="sr" name="reason" maxLength={200} style={field} />
        <button type="submit" style={button}>Preview change</button>
      </form>
      <form action={proposeCopilotAction} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="kind" value="set_product_status" />
        <strong>Hide a product from the shop</strong>
        <label htmlFor="hp">Product</label>
        <select id="hp" name="product_id" required style={field}>{products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select>
        <label htmlFor="hs">Make it</label>
        <select id="hs" name="status" style={field}><option value="draft">Draft (hidden, easy to bring back)</option><option value="archived">Archived</option></select>
        <button type="submit" style={button}>Preview change</button>
      </form>
      <h2>What it can look up</h2>
      <ul>{t.data.tools.map((x) => <li key={x.name}>{x.about}</li>)}</ul>
    </main>
  );
}
