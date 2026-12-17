"use client";

import { useState } from "react";

type Reply = { tool: string | null; data: unknown; answer: string | null; answer_status: string; notice: string };

const box: React.CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };

// Asks in plain words. The AI only chooses one of a fixed set of read-only lookups and words the result; it cannot change anything.
export default function CopilotBox({ tenantId }: { tenantId: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reply, setReply] = useState<Reply | null>(null);

  async function ask(form: HTMLFormElement) {
    const q = String(new FormData(form).get("question") ?? "");
    setBusy(true); setError(""); setReply(null);
    try {
      const res = await fetch(`/dashboard/${tenantId}/copilot/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setReply(data as Reply);
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={box}>
      <form onSubmit={(e) => { e.preventDefault(); void ask(e.currentTarget); }}>
        <label htmlFor="question">Ask about your shop</label>
        <input id="question" name="question" required minLength={3} maxLength={300} placeholder="What sold best last week?"
          style={{ display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem .6rem", margin: ".25rem 0 .75rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" }} />
        <button type="submit" disabled={busy}>{busy ? "Looking…" : "Ask"}</button>
      </form>
      <div aria-live="polite">
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {reply ? (
          <div style={{ marginTop: "1rem" }}>
            {reply.answer ? <p style={{ fontSize: "1.05rem" }}>{reply.answer}</p> : null}
            {reply.notice ? <p style={{ color: "#555", fontSize: ".9rem" }}>{reply.notice}</p> : null}
            {reply.data ? <details open={!reply.answer}><summary>Figures</summary><pre style={{ whiteSpace: "pre-wrap", fontSize: ".85rem" }}>{JSON.stringify(reply.data, null, 2)}</pre></details> : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}
