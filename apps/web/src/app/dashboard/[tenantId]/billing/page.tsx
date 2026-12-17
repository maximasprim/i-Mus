import Link from "next/link";
import { notFound } from "next/navigation";
import { createInvoice, payInvoice } from "@/app/actions";
import { apiCall, formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";
import AutoRefresh from "@/app/storefront/[slug]/auto-refresh";

type Sub = { plan_code: string; status: string; trial_ends_at: string | null; current_period_end: string | null };
type Plan = { code: string; name: string; currency: string; price_monthly_minor: number; price_annual_minor: number; trial_days: number };
type Invoice = { id: string; cycle: string; amount_minor: number; currency: string; status: string; created_at: string; paid_at: string | null };

const STATUS_TEXT: Record<string, string> = {
  trialing: "Free trial", active: "Active", past_due: "Payment overdue (grace period)", cancelled: "Cancelled",
};
const INVOICE_TEXT: Record<string, string> = {
  open: "Waiting for payment", pending: "Waiting for your M-Pesa PIN", review: "Being checked by our team", paid: "Paid", void: "Replaced",
};

export default async function Billing({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string; sent?: string }> }) {
  const { tenantId } = await params;
  const { error, saved, sent } = await searchParams;
  const [sub, invoices, plans] = await Promise.all([
    authed<Sub>(`/tenants/${tenantId}/subscription`),
    authed<Invoice[]>(`/tenants/${tenantId}/billing/invoices`),
    apiCall<Plan[]>("/plans"),
  ]);
  if (!sub.ok) {
    if (sub.status === 404 || sub.status === 422) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{sub.message}</div></main>;
  }
  const s = sub.data;
  const list = invoices.ok ? invoices.data : [];
  const paid = plans.ok ? plans.data.filter((p) => p.price_monthly_minor > 0) : [];
  const unfinished = list.find((i) => ["open", "pending", "review"].includes(i.status));
  const waiting = list.some((i) => i.status === "pending");

  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Subscription</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {sent ? <div role="status" style={okBox}>Check your phone and enter your M-Pesa PIN. This page updates by itself.</div> : null}
      {waiting ? <AutoRefresh /> : null}

      <section style={card}>
        <strong>{s.plan_code}</strong> · {STATUS_TEXT[s.status] ?? s.status}
        {s.trial_ends_at ? <div>Trial ends {s.trial_ends_at.slice(0, 10)}</div> : null}
        {s.current_period_end ? <div>Paid until {s.current_period_end.slice(0, 10)}</div> : null}
        {s.status === "past_due" ? <div role="alert" style={{ ...errorBox, marginTop: ".5rem" }}>Your subscription is overdue. Pay now to avoid cancellation.</div> : null}
        {s.status === "cancelled" ? <div role="alert" style={{ ...errorBox, marginTop: ".5rem" }}>Your subscription was cancelled. Your data is kept; pay below to reactivate.</div> : null}
      </section>

      {unfinished ? (
        <section style={card}>
          <h2 style={{ marginTop: 0 }}>Invoice to pay</h2>
          <p>{formatMoney(unfinished.amount_minor, unfinished.currency)} · {unfinished.cycle} · {INVOICE_TEXT[unfinished.status]}</p>
          {unfinished.status === "open" ? (
            <form action={payInvoice}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="invoice_id" value={unfinished.id} />
              <label htmlFor="phone">M-Pesa phone number</label>
              <input id="phone" name="phone" inputMode="tel" autoComplete="tel" placeholder="0712345678" required style={field} />
              <button type="submit" style={button}>Pay with M-Pesa</button>
            </form>
          ) : null}
        </section>
      ) : null}

      {!unfinished || unfinished.status === "open" ? (
        <section style={card}>
          <h2 style={{ marginTop: 0 }}>{unfinished ? "Choose a different plan" : "Choose a plan"}</h2>
          <form action={createInvoice}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <label htmlFor="plan_code">Plan</label>
            <select id="plan_code" name="plan_code" required style={field}>
              {paid.map((p) => <option key={p.code} value={p.code}>{p.name}: {formatMoney(p.price_monthly_minor, p.currency)} a month, {formatMoney(p.price_annual_minor, p.currency)} a year</option>)}
            </select>
            <label htmlFor="cycle">Billing</label>
            <select id="cycle" name="cycle" defaultValue="monthly" style={field}>
              <option value="monthly">Monthly (30 days)</option>
              <option value="annual">Yearly (365 days)</option>
            </select>
            <button type="submit" style={button}>Create invoice</button>
          </form>
        </section>
      ) : null}

      <h2>History</h2>
      {list.length === 0 ? <p>No invoices yet.</p> : list.map((i) => (
        <div key={i.id} style={card}>
          {formatMoney(i.amount_minor, i.currency)} · {i.cycle} · {INVOICE_TEXT[i.status] ?? i.status} · {i.created_at.slice(0, 10)}
        </div>
      ))}
    </main>
  );
}
