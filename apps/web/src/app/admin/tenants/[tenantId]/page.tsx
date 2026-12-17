import Link from "next/link";
import { notFound } from "next/navigation";
import { approveTenant, assignPlan, saveOverrides, setTenantStatus } from "@/app/actions";
import { apiCall } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Detail = {
  id: string; slug: string; name: string; status: string; business_type: string; currency: string; timezone: string;
  published_at: string | null; approved_at: string | null; created_at: string; settings: Record<string, string | number | null>;
  subscription: { plan_code: string; status: string; trial_ends_at: string | null } | null;
  product_count: number; member_count: number;
  domains: { domain: string; verified: boolean }[];
  recent_activity: { action: string; entity_type: string; created_at: string }[];
};
type Plan = { code: string; name: string };

export default async function AdminTenant({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string }>;
  searchParams: Promise<{ error?: string; saved?: string }>;
}) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const [r, plans] = await Promise.all([authed<Detail>(`/admin/tenants/${tenantId}`), apiCall<Plan[]>("/plans")]);
  if (!r.ok) {
    if (r.status === 404 || r.status === 422) notFound();
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{r.message}</div>
      </main>
    );
  }
  const t = r.data;

  return (
    <main style={page}>
      <p><Link href="/admin/tenants">← All tenants</Link></p>
      <h1>{t.name} <span style={{ color: "#555", fontWeight: 400 }}>({t.slug})</span></h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <section style={card} aria-labelledby="summary">
        <h2 id="summary" style={{ marginTop: 0 }}>Summary</h2>
        <ul style={{ paddingLeft: "1.2rem" }}>
          <li>Status: {t.status}{t.published_at ? ` · live since ${t.published_at.slice(0, 10)}` : " · not published"}</li>
          <li>Business type: {t.business_type} · {t.currency} · {t.timezone}</li>
          <li>Plan: {t.subscription ? `${t.subscription.plan_code} (${t.subscription.status})` : "none"}
            {t.subscription?.trial_ends_at ? ` · trial ends ${t.subscription.trial_ends_at.slice(0, 10)}` : ""}</li>
          <li>{t.product_count} products · {t.member_count} staff · created {t.created_at.slice(0, 10)}</li>
          {t.settings.county ? <li>Location: {[t.settings.town, t.settings.county].filter(Boolean).join(", ")}</li> : null}
          {t.settings.contact_email ? <li>Contact: {t.settings.contact_email}{t.settings.contact_phone ? ` · ${t.settings.contact_phone}` : ""}</li> : null}
        </ul>
        {t.domains.length > 0 ? (
          <p>Domains: {t.domains.map((d) => `${d.domain} (${d.verified ? "verified" : "unverified"})`).join(", ")}</p>
        ) : null}
      </section>

      <section style={card} aria-labelledby="approval">
        <h2 id="approval" style={{ marginTop: 0 }}>Approval</h2>
        <p>{t.approved_at ? `Approved on ${t.approved_at.slice(0, 10)}.` : "Not approved yet. If approval is required on this platform, the owner cannot publish until you approve."}</p>
        <form action={approveTenant}>
          <input type="hidden" name="tenant_id" value={t.id} />
          {t.approved_at ? (
            <>
              <input type="hidden" name="revoke" value="1" />
              <button type="submit" style={buttonQuiet}>Revoke approval (takes the store offline)</button>
            </>
          ) : (
            <button type="submit" style={button}>Approve store</button>
          )}
        </form>
      </section>

      <section style={card} aria-labelledby="status">
        <h2 id="status" style={{ marginTop: 0 }}>Change status</h2>
        <p style={{ color: "#555" }}>Suspending a store takes it offline and blocks its staff. Everything is recorded in the audit trail.</p>
        <form action={setTenantStatus}>
          <input type="hidden" name="tenant_id" value={t.id} />
          <label htmlFor="status-select">New status</label>
          <select id="status-select" name="status" defaultValue={t.status === "suspended" ? "active" : "suspended"} style={field}>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
            <option value="archived">Archived</option>
          </select>
          <button type="submit" style={button}>Update status</button>
        </form>
      </section>

      <section style={card} aria-labelledby="plan">
        <h2 id="plan" style={{ marginTop: 0 }}>Assign plan</h2>
        <form action={assignPlan}>
          <input type="hidden" name="tenant_id" value={t.id} />
          <label htmlFor="plan-select">Plan</label>
          <select id="plan-select" name="plan_code" defaultValue={t.subscription?.plan_code ?? ""} required style={field}>
            {plans.ok ? plans.data.map((p) => <option key={p.code} value={p.code}>{p.name}</option>) : null}
          </select>
          <label htmlFor="sub-status">Subscription status</label>
          <select id="sub-status" name="status" defaultValue="active" style={field}>
            <option value="active">Active</option>
            <option value="trialing">Trialing</option>
            <option value="past_due">Past due</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <button type="submit" style={button}>Assign plan</button>
        </form>
      </section>

      <section aria-labelledby="overrides" style={card}>
        <h2 id="overrides" style={{ marginTop: 0 }}>Plan exceptions (superadmin)</h2>
        <p style={{ color: "#555" }}>Leave a field on &quot;Follow plan&quot; or empty to use the plan. Limits take a whole number or the word unlimited. Clear everything to go back to the plan.</p>
        <form action={saveOverrides}>
          <input type="hidden" name="tenant_id" value={t.id} />
          {[["marketplace", "Marketplace"], ["custom_domain", "Custom domain"]].map(([k, label]) => (
            <div key={k}>
              <label htmlFor={`feature_${k}`}>{label}</label>
              <select id={`feature_${k}`} name={`feature_${k}`} defaultValue="" style={field}>
                <option value="">Follow plan</option><option value="on">Always on</option><option value="off">Always off</option>
              </select>
            </div>
          ))}
          {[["max_products", "Product limit"], ["max_staff", "Staff limit"], ["ai_requests_per_month", "AI requests per month"]].map(([k, label]) => (
            <div key={k}>
              <label htmlFor={`limit_${k}`}>{label}</label>
              <input id={`limit_${k}`} name={`limit_${k}`} style={field} />
            </div>
          ))}
          <button type="submit" style={button}>Save exceptions</button>
        </form>
      </section>
      <section style={card} aria-labelledby="activity">
        <h2 id="activity" style={{ marginTop: 0 }}>Recent activity</h2>
        {t.recent_activity.length === 0 ? <p>None yet.</p> : (
          <ul style={{ paddingLeft: "1.2rem" }}>
            {t.recent_activity.map((e, i) => (
              <li key={`${e.created_at}-${i}`}>{e.created_at.replace("T", " ").slice(0, 16)} UTC · {e.action}</li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
