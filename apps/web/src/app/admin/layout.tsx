import Link from "next/link";
import type { ReactNode } from "react";
import { logout } from "@/app/actions";
import { apiCall } from "@/lib/api";
import { requireToken } from "@/lib/session";
import { buttonQuiet, errorBox, page } from "@/lib/ui";

export default async function AdminLayout({ children }: { children: ReactNode }) {
  const token = await requireToken();
  const me = await apiCall<{ email: string; platform_role: string | null }>("/auth/me", { token });
  // The API enforces roles on every admin call; this check only avoids showing an empty shell to everyone else.
  if (!me.ok || me.data.platform_role === null) {
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>You do not have access to the platform admin area.</div>
        <Link href="/dashboard">Back to your stores</Link>
      </main>
    );
  }
  const canSeeOps = me.data.platform_role === "superadmin" || me.data.platform_role === "platform_ops";
  const canSeeAudit = me.data.platform_role === "superadmin" || me.data.platform_role === "security_auditor";
  return (
    <>
      <header style={{ borderBottom: "1px solid #ddd", padding: ".75rem 1.25rem", display: "flex", flexWrap: "wrap", gap: "1rem", justifyContent: "space-between", alignItems: "center" }}>
        <nav aria-label="Platform admin" style={{ display: "flex", flexWrap: "wrap", gap: "1rem", alignItems: "center" }}>
          <strong>Platform admin</strong>
          <Link href="/admin">Overview</Link>
          <Link href="/admin/tenants">Tenants</Link>
          <Link href="/admin/invoices">Invoices</Link>
          <Link href="/admin/analytics">Platform numbers</Link>
          <Link href="/admin/settings">Settings and flags</Link>
          <Link href="/admin/site">Website content</Link>
          <Link href="/admin/inquiries">Inquiries</Link>
          {canSeeOps ? <Link href="/admin/ops">Operations</Link> : null}
          {canSeeAudit ? <Link href="/admin/audit">Audit trail</Link> : null}
          <Link href="/dashboard">My stores</Link>
        </nav>
        <form action={logout}>
          <button type="submit" style={buttonQuiet}>Sign out</button>
        </form>
      </header>
      {children}
    </>
  );
}
