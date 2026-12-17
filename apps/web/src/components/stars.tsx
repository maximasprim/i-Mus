/** Read-only star rating. The visible stars are decoration; the text label is what a screen reader hears. */
export default function Stars({ value, label }: { value: number; label: string }) {
  const full = Math.round(value);
  return (
    <span role="img" aria-label={label} style={{ color: "#b45309", letterSpacing: ".05em" }}>
      {"★".repeat(Math.max(0, Math.min(5, full)))}<span style={{ color: "#c9c9c9" }}>{"★".repeat(Math.max(0, 5 - full))}</span>
    </span>
  );
}
