"use client";

import { useState } from "react";

type Preview = {
  will_create: number; will_skip: number; invalid_rows: number; errors: { row: number; message: string }[]; skipped: { row: number; message: string }[];
  ignored_columns: string[]; plan_room: number | null; over_plan: boolean; sample: { row: number; name: string; slug: string; price_minor: number; status: string }[];
};
type Queued = { id: string; total_rows: number };
type Done = { created: number; skipped: number; invalid_rows: number };

const box: React.CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };

// Check first, save second. The server checks the file again when saving; this preview is only for the person.
export default function ImportBox({ tenantId }: { tenantId: string }) {
  const [csv, setCsv] = useState("");
  const [skipInvalid, setSkipInvalid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [queued, setQueued] = useState<Queued | null>(null);
  const tooBig = error.startsWith("At most 500");

  async function send(mode: "preview" | "import" | "background") {
    setBusy(true); setError(""); setDone(null); setQueued(null);
    if (mode === "preview") setPreview(null);
    try {
      const res = await fetch(`/dashboard/${tenantId}/products/import/submit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode, csv, skip_invalid: skipInvalid }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again.");
      else if (mode === "preview") setPreview(data as Preview);
      else if (mode === "background") { setQueued(data as Queued); setPreview(null); }
      else { setDone(data as Done); setPreview(null); }
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  async function chooseFile(file: File | undefined) {
    if (!file) return;
    if (file.size > 5_000_000) { setError("That file is too large. Split it into smaller files (up to 5,000 products each)."); return; }
    setCsv(await file.text()); setPreview(null); setDone(null); setError("");
  }

  const canSave = preview !== null && preview.will_create > 0 && !preview.over_plan && (preview.invalid_rows === 0 || skipInvalid);

  return (
    <section style={box}>
      <label htmlFor="file">Choose a CSV file</label>
      <input id="file" type="file" accept=".csv,text/csv" onChange={(e) => void chooseFile(e.target.files?.[0])} style={{ display: "block", margin: ".25rem 0 .75rem" }} />
      <label htmlFor="csv">…or paste it here</label>
      <textarea id="csv" rows={8} value={csv} onChange={(e) => { setCsv(e.target.value); setPreview(null); setDone(null); }} maxLength={5_000_000}
        placeholder={"name,price,sku,description,status\nTomatoes,150,T1,Fresh and ripe,draft"}
        style={{ display: "block", width: "100%", boxSizing: "border-box", padding: ".5rem", margin: ".25rem 0 .75rem", font: "inherit" }} />
      <button type="button" disabled={busy || csv.trim() === ""} onClick={() => void send("preview")}>{busy ? "Checking…" : "Check the file"}</button>
      <div aria-live="polite">
        {error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}
        {tooBig ? (
          <p>
            Files of 501 to 5,000 products are saved in the background. Rows with problems block it unless you tick the box below.
            <br /><label><input type="checkbox" checked={skipInvalid} onChange={(e) => setSkipInvalid(e.target.checked)} /> Leave out rows with problems</label>
            <br /><button type="button" disabled={busy} onClick={() => void send("background")}>Import in the background</button>
          </p>
        ) : null}
        {queued ? <p role="status">Your file ({queued.total_rows} rows) is queued. Reload this page in a minute to see the result under Recent imports.</p> : null}
        {done ? <p role="status">Imported {done.created} product(s). {done.skipped} skipped, {done.invalid_rows} row(s) with problems left out. New products are in your product list.</p> : null}
        {preview ? (
          <div>
            <p><strong>{preview.will_create}</strong> product(s) would be created · {preview.will_skip} skipped (already in your shop) · {preview.invalid_rows} row(s) with problems.</p>
            {preview.over_plan ? <p role="alert" style={{ color: "#8a1c1c" }}>Your plan has room for {preview.plan_room} more product(s). Nothing can be imported until the file is smaller or you upgrade.</p> : null}
            {preview.ignored_columns.length > 0 ? <p>Ignored columns: {preview.ignored_columns.join(", ")}</p> : null}
            {preview.errors.length > 0 ? (
              <details open><summary>Problems to fix ({preview.errors.length})</summary>
                <ul>{preview.errors.slice(0, 100).map((e, i) => <li key={i}>Row {e.row}: {e.message}</li>)}</ul>
              </details>
            ) : null}
            {preview.skipped.length > 0 ? (
              <details><summary>Skipped rows ({preview.skipped.length})</summary>
                <ul>{preview.skipped.slice(0, 100).map((e, i) => <li key={i}>Row {e.row}: {e.message}</li>)}</ul>
              </details>
            ) : null}
            {preview.sample.length > 0 ? (
              <details><summary>First products</summary>
                <ul>{preview.sample.map((s) => <li key={s.row}>{s.name} ({s.slug}) · KES {(s.price_minor / 100).toFixed(2)} · {s.status}</li>)}</ul>
              </details>
            ) : null}
            {preview.invalid_rows > 0 ? <p><label><input type="checkbox" checked={skipInvalid} onChange={(e) => setSkipInvalid(e.target.checked)} /> Import the good rows and leave out the rows with problems</label></p> : null}
            <button type="button" disabled={busy || !canSave} onClick={() => void send("import")}>Import {preview.will_create} product(s)</button>
          </div>
        ) : null}
      </div>
    </section>
  );
}
