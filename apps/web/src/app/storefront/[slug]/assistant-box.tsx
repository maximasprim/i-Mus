"use client";

import { useState } from "react";

type Result = { slug: string; name: string; price_minor: number; from_price: boolean; in_stock: boolean };
type Reply = { results: Result[]; message: string; unsupported: string[]; notice: string; currency: string };

// Describe what you want; the answer is a list of this shop's own products. Wording never comes from the AI, only the search.
export default function AssistantBox() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reply, setReply] = useState<Reply | null>(null);

  async function ask(form: HTMLFormElement) {
    const q = String(new FormData(form).get("question") ?? "");
    setBusy(true); setError(""); setReply(null);
    try {
      const res = await fetch("/assistant", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setReply(data as Reply);
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }
  const money = (n: number, c: string) => `${c} ${(n / 100).toLocaleString("en-KE", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;

  return (
    <section aria-label="Shopping assistant" style={{ border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", margin: "1rem 0", background: "#fff" }}>
      <form onSubmit={(e) => { e.preventDefault(); void ask(e.currentTarget); }}>
        <label htmlFor="shopper-q">Tell us what you are looking for</label>
        <input id="shopper-q" name="question" required minLength={3} maxLength={300} placeholder="Running shoes under KSh 5,000 in size 42"
          style={{ display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem .6rem", margin: ".25rem 0 .75rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" }} />
        <button type="submit" disabled={busy} style={{ background: "var(--accent, #14532d)", color: "#fff", border: 0, borderRadius: 6, padding: ".5rem 1rem", fontSize: "1rem" }}>{busy ? "Searching…" : "Find products"}</button>
      </form>
      <div aria-live="polite">
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {reply ? (
          <div style={{ marginTop: "1rem" }}>
            <p>{reply.message}</p>
            {reply.unsupported.length ? <p style={{ color: "#555" }}>I could not check: {reply.unsupported.join(", ")}.</p> : null}
            <ul>{reply.results.map((r) => (
              <li key={r.slug}><strong>{r.name}</strong> — {r.from_price ? "from " : ""}{money(r.price_minor, reply.currency)}{r.in_stock ? "" : " (out of stock)"}</li>
            ))}</ul>
            <p style={{ color: "#555", fontSize: ".85rem" }}>{reply.notice}</p>
          </div>
        ) : null}
      </div>
    </section>
  );
}
