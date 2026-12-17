"use client";

import { useState } from "react";

type Suggestion = { title: string; description: string; seo_title: string; seo_description: string; tags: string[]; keywords: string[] };

const box: React.CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };
const inputStyle: React.CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem .6rem", margin: ".25rem 0 .75rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" };

// Drafts text with AI and lets the person edit it. "Use" only fills the form fields below; nothing is saved until they press Save.
export default function AiPanel({ tenantId, productId }: { tenantId: string; productId: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [s, setS] = useState<Suggestion | null>(null);
  const [applied, setApplied] = useState(false);

  async function generate(form: HTMLFormElement) {
    const fd = new FormData(form);
    setBusy(true); setError(""); setApplied(false);
    try {
      const res = await fetch(`/dashboard/${tenantId}/products/${productId}/ai`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ notes: fd.get("notes"), tone: fd.get("tone"), language: fd.get("language"), improve: fd.get("improve") === "on" }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setS(null); setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again."); }
      else { setS(data.suggestion as Suggestion); setNotice(String(data.notice ?? "")); }
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  function fill(id: string, value: string) {
    const el = document.getElementById(id) as HTMLInputElement | HTMLTextAreaElement | null;
    if (el) el.value = value;
  }

  return (
    <section style={box} aria-labelledby="ai-title">
      <h2 id="ai-title" style={{ marginTop: 0 }}>Draft with AI</h2>
      <p style={{ color: "#555" }}>AI writes a draft from this product’s details. It can be wrong, so read it, edit it and check every fact. Nothing is saved until you press Save changes.</p>
      <form onSubmit={(e) => { e.preventDefault(); void generate(e.currentTarget); }}>
        <label htmlFor="ai_notes">Anything the AI should know (optional; no phone numbers or emails)</label>
        <textarea id="ai_notes" name="notes" rows={2} maxLength={1000} style={inputStyle} />
        <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap" }}>
          <label>Tone{" "}
            <select name="tone" defaultValue="friendly"><option value="friendly">Friendly</option><option value="professional">Professional</option><option value="playful">Playful</option></select>
          </label>
          <label>Language{" "}
            <select name="language" defaultValue="en"><option value="en">English</option><option value="sw">Swahili</option></select>
          </label>
          <label><input type="checkbox" name="improve" /> Improve the current description</label>
        </div>
        <button type="submit" disabled={busy} style={{ padding: ".6rem 1rem", border: 0, borderRadius: 6, background: "var(--accent, #14532d)", color: "#fff", marginTop: ".75rem", cursor: busy ? "wait" : "pointer" }}>
          {busy ? "Writing…" : "Draft with AI"}
        </button>
      </form>
      {error ? <div role="alert" style={{ background: "#fef2f2", border: "1px solid #b91c1c", color: "#7f1d1d", padding: ".7rem .9rem", borderRadius: 6, marginTop: ".75rem" }}>{error}</div> : null}
      {s ? (
        <div style={{ marginTop: "1rem" }} role="region" aria-label="AI draft">
          {notice ? <p style={{ color: "#555" }}>{notice}</p> : null}
          <label htmlFor="ai_title_out">Title</label>
          <input id="ai_title_out" value={s.title} onChange={(e) => setS({ ...s, title: e.target.value })} maxLength={200} style={inputStyle} />
          <label htmlFor="ai_desc_out">Description</label>
          <textarea id="ai_desc_out" value={s.description} onChange={(e) => setS({ ...s, description: e.target.value })} rows={6} style={inputStyle} />
          <p style={{ color: "#555", fontSize: ".9rem" }}>
            Search title: {s.seo_title}<br />Search description: {s.seo_description}<br />
            Tags: {s.tags.join(", ") || "none"} · Keywords: {s.keywords.join(", ") || "none"}<br />
            (Copy the search text, tags and keywords into the Search engine text fields below, then save.)
          </p>
          <button type="button" onClick={() => { fill("name", s.title); fill("description", s.description); setApplied(true); }} style={{ padding: ".6rem 1rem", border: "1px solid #14532d", borderRadius: 6, background: "transparent", color: "#14532d", cursor: "pointer" }}>
            Use this title and description
          </button>
          {applied ? <span role="status" style={{ marginLeft: ".75rem" }}>Filled in below. Press “Save changes” to keep it.</span> : null}
        </div>
      ) : null}
    </section>
  );
}
