import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { card, errorBox, page } from "@/lib/ui";

type Dashboard = {
  generated_at: string;
  tenants: { total: number; by_status: Record<string, number>; published: number; new_last_30_days: number };
  subscriptions: {
    by_plan_and_status: { plan_code: string; status: string; tenants: number }[];
    trialing: number;
    trials_ending_within_7_days: number;
    contracted_mrr_minor_by_currency: Record<string, number>;
  };
  usage: { users: number; products: number };
  not_yet_available: string[];
};

function Stat({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div style={{ ...card, flex: "1 1 180px", marginBottom: 0 }}>
      <div style={{ fontSize: "1.8rem", fontWeight: 700 }}>{value}</div>
      <div>{label}</div>
      {note ? <div style={{ color: "#555", fontSize: ".85rem" }}>{note}</div> : null}
    </div>
  );
}

export default async function AdminOverview() {
  const r = await authed<Dashboard>("/admin/dashboard");
  if (!r.ok) {
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{r.message}</div>
      </main>
    );
  }
  const d = r.data;
  const mrr = Object.entries(d.subscriptions.contracted_mrr_minor_by_currency);

  return (
    <main style={page}>
      <h1>Platform overview</h1>
      <p style={{ color: "#555" }}>Every figure is counted from database records as of {new Date(d.generated_at).toUTCString()}.</p>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "1rem", marginBottom: "1.5rem" }}>
        <Stat label="Tenants" value={d.tenants.total} note={Object.entries(d.tenants.by_status).map(([s, n]) => `${n} ${s}`).join(", ") || "none yet"} />
        <Stat label="Published stores" value={d.tenants.published} />
        <Stat label="New in the last 30 days" value={d.tenants.new_last_30_days} />
        <Stat label="On trial" value={d.subscriptions.trialing} note={`${d.subscriptions.trials_ending_within_7_days} ending within 7 days`} />
        <Stat label="Users" value={d.usage.users} />
        <Stat label="Products (not archived)" value={d.usage.products} />
      </div>

      <section style={card} aria-labelledby="mrr">
        <h2 id="mrr" style={{ marginTop: 0 }}>Contracted monthly revenue</h2>
        {mrr.length === 0 ? <p>No active paid subscriptions.</p> : (
          <ul>{mrr.map(([cur, minor]) => <li key={cur}>{formatMoney(minor, cur)}</li>)}</ul>
        )}
        <p style={{ color: "#555", marginBottom: 0 }}>
          This is the monthly price of active paid plans, not money collected. Billing has not been built yet, so no payments have been taken.
        </p>
      </section>

      <section style={card} aria-labelledby="plans">
        <h2 id="plans" style={{ marginTop: 0 }}>Subscriptions by plan</h2>
        {d.subscriptions.by_plan_and_status.length === 0 ? <p>None yet.</p> : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ borderCollapse: "collapse", minWidth: 320 }}>
              <thead>
                <tr><th align="left">Plan</th><th align="left">Status</th><th align="right">Tenants</th></tr>
              </thead>
              <tbody>
                {d.subscriptions.by_plan_and_status.map((row) => (
                  <tr key={`${row.plan_code}-${row.status}`}>
                    <td style={{ paddingRight: "1.5rem" }}>{row.plan_code}</td>
                    <td style={{ paddingRight: "1.5rem" }}>{row.status}</td>
                    <td align="right">{row.tenants}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section style={card} aria-labelledby="missing">
        <h2 id="missing" style={{ marginTop: 0 }}>Not available yet</h2>
        <p style={{ marginBottom: 0 }}>
          These have no data source yet, so they are not shown (rather than shown as zero): {d.not_yet_available.map((m) => m.replace(/_/g, " ")).join(", ")}.
        </p>
      </section>
    </main>
  );
}
