import Link from "next/link";
import { authed } from "@/lib/session";
import { buttonQuiet, errorBox, field, page } from "@/lib/ui";

type Event = {
  id: string; tenant_id: string | null; actor_user_id: string | null; action: string; entity_type: string;
  entity_id: string | null; request_id: string | null; created_at: string; meta: Record<string, unknown> | null;
};
type AuditPage = { items: Event[]; total: number; limit: number; offset: number };

const PAGE_SIZE = 50;

export default async function Audit({
  searchParams,
}: {
  searchParams: Promise<{ tenant_id?: string; action?: string; offset?: string }>;
}) {
  const { tenant_id = "", action = "", offset } = await searchParams;
  const start = Math.max(0, Number.parseInt(offset ?? "0", 10) || 0);

  const qs = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(start) });
  if (tenant_id) qs.set("tenant_id", tenant_id);
  if (action) qs.set("action", action);

  const r = await authed<AuditPage>(`/admin/audit?${qs.toString()}`);
  if (!r.ok) {
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>
          {r.status === 403 ? "The audit trail is limited to superadmins and security auditors." : r.message}
        </div>
      </main>
    );
  }
  const { items, total } = r.data;

  const link = (newOffset: number) => {
    const next = new URLSearchParams();
    if (tenant_id) next.set("tenant_id", tenant_id);
    if (action) next.set("action", action);
    next.set("offset", String(newOffset));
    return `/admin/audit?${next.toString()}`;
  };

  return (
    <main style={page}>
      <h1>Audit trail</h1>
      <form method="get" style={{ display: "flex", flexWrap: "wrap", gap: ".75rem", alignItems: "end" }}>
        <div style={{ flex: "2 1 260px" }}>
          <label htmlFor="tenant_id">Tenant id</label>
          <input id="tenant_id" name="tenant_id" defaultValue={tenant_id} style={field} />
        </div>
        <div style={{ flex: "1 1 200px" }}>
          <label htmlFor="action">Action</label>
          <input id="action" name="action" defaultValue={action} placeholder="e.g. tenant.published" maxLength={80} style={field} />
        </div>
        <button type="submit" style={{ ...buttonQuiet, marginBottom: ".9rem" }}>Filter</button>
      </form>

      <p>{total} event{total === 1 ? "" : "s"}</p>
      {items.length === 0 ? <p>No events match.</p> : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%", minWidth: 720 }}>
            <caption style={{ position: "absolute", left: "-9999px" }}>Audit events, newest first</caption>
            <thead>
              <tr>
                <th align="left" scope="col">When (UTC)</th>
                <th align="left" scope="col">Action</th>
                <th align="left" scope="col">Tenant</th>
                <th align="left" scope="col">Details</th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id} style={{ borderTop: "1px solid #ddd", verticalAlign: "top" }}>
                  <td style={{ padding: ".4rem .75rem .4rem 0", whiteSpace: "nowrap" }}>{e.created_at.replace("T", " ").slice(0, 19)}</td>
                  <td style={{ paddingRight: ".75rem" }}>{e.action}</td>
                  <td style={{ paddingRight: ".75rem" }}>
                    {e.tenant_id ? <Link href={`/admin/tenants/${e.tenant_id}`}>{e.tenant_id.slice(0, 8)}…</Link> : "platform"}
                  </td>
                  <td style={{ color: "#555", fontSize: ".9rem" }}>
                    {e.entity_type}{e.entity_id ? ` ${e.entity_id.slice(0, 8)}…` : ""}
                    {e.meta ? ` · ${JSON.stringify(e.meta)}` : ""}
                    {e.request_id ? ` · req ${e.request_id.slice(0, 8)}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE ? (
        <p>
          {start > 0 ? <Link href={link(Math.max(0, start - PAGE_SIZE))}>← Newer</Link> : null}
          {start > 0 && start + PAGE_SIZE < total ? " · " : null}
          {start + PAGE_SIZE < total ? <Link href={link(start + PAGE_SIZE)}>Older →</Link> : null}
        </p>
      ) : null}
    </main>
  );
}
