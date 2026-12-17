"use client";

import { useState } from "react";

type Kind = { kind: string; label: string; needs_products: number };
type Product = { id: string; name: string };
type Draft = { title: string; body: string; subject?: string; products?: string[]; segment?: string };
type Reply = { label: string; drafts: Draft[]; notes: string[] };

const box: React.CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };
const field: React.CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem .6rem", margin: ".25rem 0 .75rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" };

// Drafts only. Nothing here sends or publishes: each draft has a Copy button and the person posts it themselves.
export default function MarketingBox({ tenantId, kinds, products }: { tenantId: string; kinds: Kind[]; products: Product[] }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reply, setReply] = useState<Reply | null>(null);
  const [copied, setCopied] = useState(-1);

  async function go(form: HTMLFormElement) {
    const fd = new FormData(form);
    setBusy(true); setError(""); setReply(null); setCopied(-1);
    try {
      const res = await fetch(`/dashboard/${tenantId}/marketing/draft`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: fd.get("kind"), product_ids: fd.getAll("product_ids"), goal: fd.get("goal"), offer: fd.get("offer"), tone: fd.get("tone"), language: fd.get("language") }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setReply(data as Reply);
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  async function copy(i: number, d: Draft) {
    try {
      await navigator.clipboard.writeText(d.subject ? `${d.subject}\n\n${d.body}` : d.body);
      setCopied(i);
    } catch {
      setError("Could not copy. Select the text and copy it yourself.");
    }
  }

  return (
    <>
      <section style={box}>
        <form onSubmit={(e) => { e.preventDefault(); void go(e.currentTarget); }}>
          <label htmlFor="kind">What do you need?</label>
          <select id="kind" name="kind" style={field}>
            {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.label}{k.needs_products ? ` (pick ${k.needs_products}+ products)` : ""}</option>)}
          </select>
          <fieldset style={{ ...field, border: "1px solid #bbb" }}>
            <legend>Products to feature (up to 5, needed for promotions and bundles)</legend>
            {products.length === 0 ? <p>No products yet.</p> : products.map((p) => (
              <label key={p.id} style={{ display: "block" }}><input type="checkbox" name="product_ids" value={p.id} /> {p.name}</label>
            ))}
          </fieldset>
          <label htmlFor="offer">Offer you are really running (the only discount the drafts may mention; leave empty for none)</label>
          <input id="offer" name="offer" maxLength={200} placeholder="10% off with code KARIBU until Sunday" style={field} />
          <label htmlFor="goal">Goal (optional)</label>
          <input id="goal" name="goal" maxLength={300} placeholder="Bring back customers who have not ordered in a while" style={field} />
          <label htmlFor="tone">Tone</label>
          <select id="tone" name="tone" style={field}><option value="friendly">Friendly</option><option value="professional">Professional</option><option value="playful">Playful</option></select>
          <label htmlFor="language">Language</label>
          <select id="language" name="language" style={field}><option value="en">English</option><option value="sw">Swahili</option></select>
          <button type="submit" disabled={busy}>{busy ? "Writing…" : "Write drafts"}</button>
        </form>
      </section>
      <div aria-live="polite">
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {reply ? (
          <>
            <h2>{reply.label}</h2>
            {reply.notes.map((n) => <p key={n} style={{ color: "#555" }}>{n}</p>)}
            {reply.drafts.map((d, i) => (
              <article key={i} style={box}>
                <h3 style={{ marginTop: 0 }}>{d.title}{d.segment ? ` (${d.segment})` : ""}</h3>
                {d.subject ? <p><strong>Subject:</strong> {d.subject}</p> : null}
                <p style={{ whiteSpace: "pre-wrap" }}>{d.body}</p>
                {d.products ? <p style={{ color: "#555" }}>Products: {d.products.join(", ")}</p> : null}
                <button type="button" onClick={() => void copy(i, d)}>{copied === i ? "Copied" : "Copy"}</button>
              </article>
            ))}
          </>
        ) : null}
      </div>
    </>
  );
}
