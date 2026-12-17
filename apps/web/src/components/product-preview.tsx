"use client";

import { useState } from "react";

// An illustration, not a live screen: every number below is made-up sample data and says so.
const VIEWS = {
  Orders: { title: "Today's orders", rows: [["#1042", "Paid", "KES 1,850"], ["#1041", "Ready to dispatch", "KES 640"], ["#1040", "Waiting for payment", "KES 3,200"]] },
  Stock: { title: "Low stock", rows: [["Tomatoes (crate)", "3 left", "Reorder"], ["Onions (5 kg)", "9 left", "OK"], ["Kale bunch", "2 left", "Reorder"]] },
  Copilot: { title: "Ask about your shop", rows: [["You", "What sold best last week?", ""], ["Copilot", "Tomatoes: 42 units, KES 12,600 (from your orders)", ""], ["Copilot", "Propose: add 20 units of Tomatoes?  [Preview] [Confirm]", ""]] },
} as const;
type Tab = keyof typeof VIEWS;

export default function ProductPreview() {
  const [tab, setTab] = useState<Tab>("Orders");
  const v = VIEWS[tab];
  return (
    <div className="card">
      <div className="tabs" role="tablist" aria-label="Product preview">
        {(Object.keys(VIEWS) as Tab[]).map((t) => (
          <button key={t} role="tab" id={`tab-${t}`} aria-selected={tab === t} aria-controls="preview-panel" onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>
      <div id="preview-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} key={tab} className="fade">
        <strong>{v.title}</strong>
        <table style={{ width: "100%", borderCollapse: "collapse", marginTop: ".5rem" }}>
          <tbody>{v.rows.map((r, i) => (
            <tr key={i} style={{ borderTop: "1px solid var(--line)" }}>{r.map((c, j) => <td key={j} style={{ padding: ".5rem .4rem" }}>{c}</td>)}</tr>
          ))}</tbody>
        </table>
        <p style={{ color: "var(--muted)", fontSize: ".9rem", marginBottom: 0 }}>Illustration with sample data.</p>
      </div>
    </div>
  );
}
