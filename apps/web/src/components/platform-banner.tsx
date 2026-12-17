import { apiCall } from "@/lib/api";

type Status = { maintenance: { on: boolean; message: string }; announcement: { level: string; text: string } | null };

/** A strip across the top when the platform has an announcement or is in maintenance. Silent if the status cannot be read. */
export default async function PlatformBanner() {
  const r = await apiCall<Status>("/platform/status");
  if (!r.ok) return null;
  const { maintenance, announcement } = r.data;
  const items = [
    ...(maintenance.on ? [{ level: "critical", text: maintenance.message || "We are doing maintenance. Ordering and sign-up are paused for a short while." }] : []),
    ...(announcement ? [announcement] : []),
  ];
  if (items.length === 0) return null;
  return (
    <div role="status">
      {items.map((a, n) => (
        <p key={n} style={{ margin: 0, padding: ".5rem 1rem", textAlign: "center", background: a.level === "critical" ? "#7f1d1d" : a.level === "warning" ? "#78350f" : "#1e3a5f", color: "#fff" }}>{a.text}</p>
      ))}
    </div>
  );
}
