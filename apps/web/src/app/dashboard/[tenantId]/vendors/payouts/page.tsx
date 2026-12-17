import Link from "next/link";
import PrintButton from "@/components/print-button";
import { notFound } from "next/navigation";
import { cancelPayout, createPayout, markPayoutPaid, resolveDisbursement, sendPayoutMpesa } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Payout = { id: string; vendor: string; from: string; to: string; currency: string; gross_minor: number; refund_minor: number; commission_minor: number; net_minor: number; status: string; reference: string | null; disbursement: { id: string; status: string; result_desc: string; receipt: string | null } | null };
type Vendor = { id: string; name: string; status: string };

export default async function Payouts({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const [p, v] = await Promise.all([
    authed<{ payouts: Payout[]; b2c_available: boolean }>(`/tenants/${tenantId}/vendors/payouts`),
    authed<{ vendors: Vendor[] }>(`/tenants/${tenantId}/vendors`),
  ]);
  if (!p.ok) {
    if (p.status === 404 || p.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{p.message}</div></main>;
  }
  const sellers = v.ok ? v.data.vendors.filter((x) => x.status === "approved" || x.status === "suspended") : [];
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}/vendors`}>← Marketplace sellers</Link> · <Link href={`/dashboard/${tenantId}/vendors/statements`}>Statements</Link></p>
      <h1>Seller payouts</h1>
      <p><PrintButton /></p>
      <p>A payout records what you owe a seller for a finished period. You can pay the seller yourself (M-Pesa or bank) and enter the payment reference here.{p.data.b2c_available ? " Automatic M-Pesa sending is switched on for this shop: you can also send a payout from here after typing its amount to confirm." : " Automatic sending is not switched on for this shop."}</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <form action={createPayout} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <label htmlFor="vendor_id">Seller</label>
        <select id="vendor_id" name="vendor_id" required style={field}>{sellers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <label htmlFor="from">From</label>
        <input id="from" name="from" type="date" required style={field} />
        <label htmlFor="to">To (must be before today)</label>
        <input id="to" name="to" type="date" required style={field} />
        <button type="submit" style={button}>Record payout</button>
      </form>
      {p.data.payouts.length === 0 ? <p>No payouts yet.</p> : p.data.payouts.map((x) => (
        <section key={x.id} style={card}>
          <h2 style={{ fontSize: "1.1rem" }}>{x.vendor}: {formatMoney(x.net_minor, x.currency)} <small>({x.status})</small></h2>
          <p>{x.from} to {x.to}. Sales {formatMoney(x.gross_minor, x.currency)}, refunds {formatMoney(x.refund_minor, x.currency)}, commission {formatMoney(x.commission_minor, x.currency)}.{x.reference ? ` Reference: ${x.reference}.` : ""}</p>
          {x.disbursement ? <p role="status">M-Pesa payment: <strong>{x.disbursement.status}</strong>{x.disbursement.receipt ? ` (${x.disbursement.receipt})` : ""}{x.disbursement.result_desc ? `. ${x.disbursement.result_desc}` : ""}</p> : null}
          {x.disbursement && (x.disbursement.status === "unknown" || x.disbursement.status === "needs_review") ? (
            <form action={resolveDisbursement} style={{ marginBottom: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="disbursement_id" value={x.disbursement.id} />
              <p>We could not confirm this payment. Check your M-Pesa statement, then say what happened.</p>
              <label htmlFor={`o-${x.id}`}>What happened?</label>
              <select id={`o-${x.id}`} name="outcome" style={field}><option value="failed">The money did not leave</option><option value="paid">The money was sent</option></select>
              <label htmlFor={`r-${x.id}`}>M-Pesa code (if sent)</label>
              <input id={`r-${x.id}`} name="reference" maxLength={40} style={field} />
              <button type="submit" style={button}>Save</button>
            </form>
          ) : null}
          {x.status === "pending" && p.data.b2c_available && (!x.disbursement || x.disbursement.status === "failed") ? (
            <form action={sendPayoutMpesa} style={{ marginBottom: ".5rem" }}>
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="payout_id" value={x.id} />
              <label htmlFor={`c-${x.id}`}>Type the amount to send to {x.vendor} ({x.currency}, whole shillings)</label>
              <input id={`c-${x.id}`} name="confirm_amount" inputMode="numeric" required style={field} />
              <button type="submit" style={button}>Send by M-Pesa</button>
            </form>
          ) : null}
          {x.status === "pending" ? (
            <>
              <form action={markPayoutPaid}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="payout_id" value={x.id} />
                <label htmlFor={`ref-${x.id}`}>Payment reference</label>
                <input id={`ref-${x.id}`} name="reference" required minLength={4} maxLength={40} style={field} />
                <button type="submit" style={button}>Mark as paid</button>
              </form>
              <form action={cancelPayout} style={{ marginTop: ".5rem" }}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="payout_id" value={x.id} />
                <button type="submit" style={buttonQuiet}>Cancel</button>
              </form>
            </>
          ) : null}
        </section>
      ))}
    </main>
  );
}
