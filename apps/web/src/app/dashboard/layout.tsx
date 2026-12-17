import Link from "next/link";
import type { ReactNode } from "react";
import { logout } from "@/app/actions";
import { apiCall } from "@/lib/api";
import { requireToken } from "@/lib/session";
import { buttonQuiet } from "@/lib/ui";

export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const token = await requireToken(); // unauthenticated visitors are sent to /login
  const me = await apiCall<{ platform_role: string | null }>("/auth/me", { token });
  const isStaff = me.ok && me.data.platform_role !== null;
  return (
    <>
      <header style={{ borderBottom: "1px solid #ddd", padding: ".75rem 1.25rem", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <Link href="/dashboard" style={{ fontWeight: 700, color: "#111", textDecoration: "none" }}>Commerce SaaS</Link>
        <nav style={{ display: "flex", gap: "1rem", alignItems: "center" }}>
          {isStaff ? <Link href="/admin">Platform admin</Link> : null}
          <form action={logout}>
            <button type="submit" style={buttonQuiet}>Sign out</button>
          </form>
        </nav>
      </header>
      {children}
    </>
  );
}
