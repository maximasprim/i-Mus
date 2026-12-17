import Link from "next/link";
import { authed } from "@/lib/session";
import { card, errorBox, page } from "@/lib/ui";

type Finding = { id: string; category: string; severity: "attention" | "info"; title: string; detail: string; tenants: { id: string; slug: string; name: string }[] };
type Summary = { headline: string; attention: number; generated_at: string; findings: Finding[]; shops: { total: number; active: number; suspended: number; published: number }; capped: boolean; shop_cap: number };

const GROUPS: Record<string, string> = { onboarding: "Onboarding", churn: "Subscriptions and churn", usage: "Usage", integrations: "Integrations and operations", ai_spend: "AI spend" };

export default async function Ops() {
  const r = await authed<Summary>("/admin/ops/summary");
  if (!r.ok) {
    return <main style={page}><div role="alert" style={errorBox}>{r.status === 403 ? "Only superadmins and platform operations staff can see this summary." : r.message}</div></main>;
  }
  const d = r.data;
  return (
    <main style={page}>
      <h1>Operations summary</h1>
      <p>{d.headline} Counts and totals only: no customer data is shown, and nothing here acts on a shop. Written from fixed rules, not by AI. Updated {new Date(d.generated_at).toLocaleString("en-KE", { timeZone: "Africa/Nairobi" })}.</p>
      <p>{d.shops.total} shops ({d.shops.active} active, {d.shops.published} live, {d.shops.suspended} suspended).{d.capped ? ` Only the oldest ${d.shop_cap} shops are included.` : ""}</p>
      {Object.entries(GROUPS).map(([key, label]) => {
        const items = d.findings.filter((f) => f.category === key);
        if (items.length === 0) return null;
        return (
          <section key={key}>
            <h2>{label}</h2>
            {items.map((f) => (
              <article key={f.id} style={card}>
                <p style={{ margin: 0, color: "#555" }}>{f.severity === "attention" ? "Needs attention" : "For information"}</p>
                <h3 style={{ margin: ".25rem 0" }}>{f.title}</h3>
                <p>{f.detail}</p>
                {f.tenants.length ? <p>{f.tenants.map((t, i) => <span key={t.id}>{i ? ", " : ""}<Link href={`/admin/tenants/${t.id}`}>{t.name}</Link></span>)}</p> : null}
              </article>
            ))}
          </section>
        );
      })}
    </main>
  );
}
