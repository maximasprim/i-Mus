import Link from "next/link";
import { createTenantForOwner } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, page } from "@/lib/ui";

type Row = {
  id: string; slug: string; name: string; status: string; published: boolean;
  plan_code: string | null; subscription_status: string | null; product_count: number; member_count: number; created_at: string;
};
type TenantPage = { items: Row[]; total: number; limit: number; offset: number };

const PAGE_SIZE = 25;
const STATUSES = ["pending", "active", "suspended", "archived"];

export default async function AdminTenants({
  searchParams,
}: {
  searchParams: Promise<{ q?: string; status?: string; plan?: string; offset?: string; error?: string }>;
}) {
  const { q = "", status = "", plan = "", offset, error } = await searchParams;
  const start = Math.max(0, Number.parseInt(offset ?? "0", 10) || 0);

  const qs = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(start) });
  if (q) qs.set("q", q);
  if (STATUSES.includes(status)) qs.set("status", status);
  if (plan) qs.set("plan", plan);

  const r = await authed<TenantPage>(`/admin/tenants?${qs.toString()}`);
  if (!r.ok) {
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{r.message}</div>
      </main>
    );
  }
  const { items, total } = r.data;

  const link = (newOffset: number) => {
    const next = new URLSearchParams();
    if (q) next.set("q", q);
    if (status) next.set("status", status);
    if (plan) next.set("plan", plan);
    next.set("offset", String(newOffset));
    return `/admin/tenants?${next.toString()}`;
  };

  return (
    <main style={page}>
      <h1>Tenants</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <details style={card}>
        <summary>Create a shop for a business (superadmin only)</summary>
        <form action={createTenantForOwner}>
          <p style={{ color: "#555" }}>The owner must already have registered an account. The shop is approved immediately and the account becomes its owner.</p>
          <label htmlFor="c-name">Shop name</label>
          <input id="c-name" name="name" required minLength={2} maxLength={160} style={field} />
          <label htmlFor="c-slug">Store URL name (letters, numbers, hyphens)</label>
          <input id="c-slug" name="slug" required minLength={3} maxLength={40} style={field} />
          <label htmlFor="c-owner">Owner&apos;s account email</label>
          <input id="c-owner" name="owner_email" type="email" required style={field} />
          <label htmlFor="c-plan">Plan code (optional; default plan if empty)</label>
          <input id="c-plan" name="plan_code" maxLength={40} style={field} />
          <button type="submit" style={button}>Create shop</button>
        </form>
      </details>
      <form method="get" style={{ display: "flex", flexWrap: "wrap", gap: ".75rem", alignItems: "end", marginBottom: "1rem" }}>
        <div style={{ flex: "2 1 220px" }}>
          <label htmlFor="q">Search name or URL</label>
          <input id="q" name="q" defaultValue={q} maxLength={100} style={field} />
        </div>
        <div style={{ flex: "1 1 140px" }}>
          <label htmlFor="status">Status</label>
          <select id="status" name="status" defaultValue={status} style={field}>
            <option value="">Any</option>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div style={{ flex: "1 1 140px" }}>
          <label htmlFor="plan">Plan code</label>
          <input id="plan" name="plan" defaultValue={plan} maxLength={40} style={field} />
        </div>
        <button type="submit" style={{ ...buttonQuiet, marginBottom: ".9rem" }}>Filter</button>
      </form>

      <p>{total} tenant{total === 1 ? "" : "s"}</p>
      {items.length === 0 ? <p>No tenants match.</p> : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%", minWidth: 640 }}>
            <caption style={{ position: "absolute", left: "-9999px" }}>Tenants</caption>
            <thead>
              <tr>
                <th align="left" scope="col">Store</th>
                <th align="left" scope="col">Status</th>
                <th align="left" scope="col">Plan</th>
                <th align="right" scope="col">Products</th>
                <th align="right" scope="col">Staff</th>
                <th align="left" scope="col">Created</th>
              </tr>
            </thead>
            <tbody>
              {items.map((t) => (
                <tr key={t.id} style={{ borderTop: "1px solid #ddd" }}>
                  <td style={{ padding: ".5rem .5rem .5rem 0" }}>
                    <Link href={`/admin/tenants/${t.id}`}>{t.name}</Link> <span style={{ color: "#555" }}>({t.slug})</span>
                  </td>
                  <td>{t.status}{t.published ? " · live" : ""}</td>
                  <td>{t.plan_code ?? "none"}{t.subscription_status ? ` (${t.subscription_status})` : ""}</td>
                  <td align="right">{t.product_count}</td>
                  <td align="right">{t.member_count}</td>
                  <td>{t.created_at.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE ? (
        <p>
          {start > 0 ? <Link href={link(Math.max(0, start - PAGE_SIZE))}>← Previous</Link> : null}
          {start > 0 && start + PAGE_SIZE < total ? " · " : null}
          {start + PAGE_SIZE < total ? <Link href={link(start + PAGE_SIZE)}>Next →</Link> : null}
        </p>
      ) : null}
    </main>
  );
}
