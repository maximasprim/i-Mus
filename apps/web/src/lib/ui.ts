import type { CSSProperties } from "react";

export const page: CSSProperties = { maxWidth: 920, margin: "0 auto", padding: "1.5rem 1.25rem 4rem" };
export const card: CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };
export const field: CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", padding: ".6rem .7rem", margin: ".25rem 0 .9rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" };
export const button: CSSProperties = { padding: ".65rem 1.1rem", border: 0, borderRadius: 6, background: "var(--accent, #14532d)", color: "#fff", fontSize: "1rem", cursor: "pointer" };
export const buttonQuiet: CSSProperties = { ...button, background: "transparent", color: "var(--accent, #14532d)", border: "1px solid var(--accent, #14532d)" };
export const errorBox: CSSProperties = { background: "#fef2f2", border: "1px solid #b91c1c", color: "#7f1d1d", padding: ".7rem .9rem", borderRadius: 6, marginBottom: "1rem" };
export const okBox: CSSProperties = { background: "#f0fdf4", border: "1px solid #15803d", color: "#14532d", padding: ".7rem .9rem", borderRadius: 6, marginBottom: "1rem" };
