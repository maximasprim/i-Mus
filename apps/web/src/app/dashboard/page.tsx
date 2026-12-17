import Link from "next/link";
import { createTenant, resendVerification } from "@/app/actions";
import { apiCall } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Tenant = { id: string; slug: string; name: string; status: string; role_key: string | null };
type Plan = { code: string; name: string; price_monthly_minor: number; trial_days: number; currency: string };

export default async function DashboardHome({ searchParams }: { searchParams: Promise<{ error?: string; ok?: string }> }) {
  const { error, ok } = await searchParams;
  const [mine, plans, me] = await Promise.all([authed<Tenant[]>("/tenants"), apiCall<Plan[]>("/plans"), authed<{ email_verified: boolean }>("/auth/me")]);
  // Paid plans without a trial cannot be chosen until billing exists, so they are not offered.
  const choosable = plans.ok ? plans.data.filter((p) => p.price_monthly_minor === 0 || p.trial_days > 0) : [];

  return (
    <main style={page}>
      <h1>Your stores</h1>
      <p><Link href="/dashboard/security">Account security</Link></p>
      {ok ? <div role="status" style={okBox}>{ok}</div> : null}
      {me.ok && !me.data.email_verified ? (
        <form action={resendVerification} style={card}>
          Your email address is not confirmed yet. Check your inbox for the link. <button type="submit" style={buttonQuiet}>Send it again</button>
        </form>
      ) : null}
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {!mine.ok ? <div role="alert" style={errorBox}>{mine.message}</div> : null}

      {mine.ok && mine.data.length === 0 ? <p>You have no stores yet. Create your first one below.</p> : null}
      {mine.ok &&
        mine.data.map((t) => (
          <div key={t.id} style={card}>
            <strong>{t.name}</strong> <span style={{ color: "#555" }}>({t.slug}) · {t.status} · {t.role_key}</span>
            <div style={{ marginTop: ".5rem" }}>
              <Link href={`/dashboard/${t.id}`}>Set up and publish</Link> · <Link href={`/dashboard/${t.id}/products`}>Products</Link>
            </div>
          </div>
        ))}

      <h2>Create a store</h2>
      <form action={createTenant} style={card}>
        <label htmlFor="name">Store name</label>
        <input id="name" name="name" required minLength={2} maxLength={160} style={field} />
        <label htmlFor="slug">Store URL (letters, numbers and hyphens)</label>
        <input id="slug" name="slug" required pattern="[a-z0-9][a-z0-9\-]{1,38}[a-z0-9]" style={field} />
        <label htmlFor="plan_code">Plan</label>
        <select id="plan_code" name="plan_code" style={field} defaultValue="">
          <option value="">Default (free)</option>
          {choosable.map((p) => (
            <option key={p.code} value={p.code}>
              {p.name}
              {p.trial_days > 0 ? ` (${p.trial_days}-day trial)` : ""}
            </option>
          ))}
        </select>
        <button type="submit" style={button}>Create store</button>
      </form>
    </main>
  );
}
