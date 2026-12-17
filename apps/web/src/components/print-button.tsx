"use client";

// Opens the browser's print dialog; "Save as PDF" is one of its destinations. The screen's menus and buttons are hidden when printing.
export default function PrintButton({ label = "Print or save as PDF" }: { label?: string }) {
  return (
    <>
      <style>{"@media print { header, nav, .no-print, button, form { display: none !important; } main { max-width: none !important; padding: 0 !important; } }"}</style>
      <button type="button" className="no-print" onClick={() => window.print()} style={{ padding: ".5rem .9rem", border: "1px solid #14532d", background: "transparent", color: "#14532d", borderRadius: 6, cursor: "pointer" }}>{label}</button>
    </>
  );
}
