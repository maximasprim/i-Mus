"use client";

import { useState } from "react";

type Result = {
  size: { width: number; height: number } | null;
  quality: { code: string; severity: string; message: string }[];
  duplicates: { product_id: string; product_name: string }[];
  suggestion: { category: string | null; attributes: { label: string; value: string }[]; description: string | null; alt_text: string | null } | null;
  ai_status: string; ai_message: string; notice: string;
};

// Checks one saved photo. Suggestions are shown for the person to use or ignore; nothing is saved from here.
export default function PhotoCheck({ tenantId, productId, imageId }: { tenantId: string; productId: string; imageId: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [r, setR] = useState<Result | null>(null);
  const [used, setUsed] = useState(false);

  async function check(ai: boolean) {
    setBusy(true); setError(""); setUsed(false);
    try {
      const res = await fetch(`/dashboard/${tenantId}/products/${productId}/photo-check/${imageId}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ai }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else setR(data as Result);
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  function useDescription(text: string) {
    const el = document.getElementById("description") as HTMLTextAreaElement | null;
    if (el) { el.value = text; setUsed(true); }
  }

  return (
    <div style={{ marginTop: ".4rem" }}>
      <button type="button" disabled={busy} onClick={() => void check(true)} style={{ fontSize: ".85rem" }}>{busy ? "Checking…" : "Check photo"}</button>
      <div aria-live="polite" style={{ fontSize: ".85rem" }}>
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {r ? (
          <>
            {r.size ? <p style={{ margin: ".4rem 0 0" }}>{r.size.width}×{r.size.height} pixels</p> : null}
            {r.quality.length === 0 ? <p style={{ margin: ".25rem 0 0" }}>No size or shape problems found.</p> : <ul style={{ paddingLeft: "1.1rem" }}>{r.quality.map((q) => <li key={q.code}>{q.message}</li>)}</ul>}
            {r.duplicates.length ? <p>The same photo is also on: {r.duplicates.map((d) => d.product_name).join(", ")}.</p> : null}
            {r.ai_status === "ok" && r.suggestion ? (
              <div>
                {r.suggestion.category ? <p>Possible category: <strong>{r.suggestion.category}</strong> (choose it in Details if it is right)</p> : null}
                {r.suggestion.attributes.length ? <p>Seen in the photo: {r.suggestion.attributes.map((a) => `${a.label}: ${a.value}`).join(", ")}</p> : null}
                {r.suggestion.alt_text ? <p>Screen-reader text: “{r.suggestion.alt_text}”</p> : null}
                {r.suggestion.description ? (
                  <p>Draft: {r.suggestion.description}{" "}<button type="button" onClick={() => useDescription(r.suggestion!.description!)}>Use as description</button>{used ? " Filled in below; press Save changes to keep it." : ""}</p>
                ) : null}
              </div>
            ) : r.ai_message ? <p style={{ color: "#555" }}>{r.ai_message}</p> : null}
            <p style={{ color: "#555" }}>{r.notice}</p>
          </>
        ) : null}
      </div>
    </div>
  );
}
