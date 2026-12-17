"use client";

import { useState } from "react";

type Reply = { answer: string | null; sources: string[]; escalate: boolean; reason: string | null; message: string; notice: string };

const field: React.CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem .6rem", margin: ".25rem 0 .75rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" };
const btn: React.CSSProperties = { background: "var(--accent, #14532d)", color: "#fff", border: 0, borderRadius: 6, padding: ".5rem 1rem", fontSize: "1rem" };

// Answers only from the shop's own approved information. Anything it cannot answer, or that is sensitive, offers a form to reach a person.
export default function SupportBox() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reply, setReply] = useState<Reply | null>(null);
  const [asked, setAsked] = useState("");
  const [sent, setSent] = useState("");

  async function ask(form: HTMLFormElement) {
    const q = String(new FormData(form).get("question") ?? "");
    setBusy(true); setError(""); setReply(null); setSent(""); setAsked(q);
    try {
      const res = await fetch("/support/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setReply(data as Reply);
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  async function handoff(form: HTMLFormElement) {
    const fd = new FormData(form);
    setBusy(true); setError("");
    try {
      const res = await fetch("/support/request", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: fd.get("name"), contact: fd.get("contact"), message: fd.get("message"), reason: reply?.reason ?? null }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setSent(String(data.message ?? "Thank you."));
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Help" style={{ border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", margin: "1rem 0", background: "#fff" }}>
      <form onSubmit={(e) => { e.preventDefault(); void ask(e.currentTarget); }}>
        <label htmlFor="support-q">Questions about delivery, returns or payments? Ask here</label>
        <input id="support-q" name="question" required minLength={3} maxLength={300} placeholder="How long does delivery take?" style={field} />
        <button type="submit" disabled={busy} style={btn}>{busy ? "Looking…" : "Ask"}</button>
      </form>
      <div aria-live="polite">
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {reply?.answer ? (
          <div style={{ marginTop: "1rem" }}>
            <p>{reply.answer}</p>
            <p style={{ color: "#555", fontSize: ".85rem" }}>{reply.notice}</p>
          </div>
        ) : null}
        {reply?.escalate && !sent ? (
          <form onSubmit={(e) => { e.preventDefault(); void handoff(e.currentTarget); }} style={{ marginTop: "1rem" }}>
            <p>{reply.message}</p>
            <label htmlFor="sp-name">Your name</label>
            <input id="sp-name" name="name" required maxLength={80} style={field} />
            <label htmlFor="sp-contact">Phone or email</label>
            <input id="sp-contact" name="contact" required maxLength={120} style={field} />
            <label htmlFor="sp-msg">What do you need help with?</label>
            <textarea id="sp-msg" name="message" required minLength={5} maxLength={1000} rows={3} defaultValue={asked} style={field} />
            <button type="submit" disabled={busy} style={btn}>Send to the shop</button>
          </form>
        ) : null}
        {sent ? <p role="status">{sent}</p> : null}
      </div>
    </section>
  );
}
