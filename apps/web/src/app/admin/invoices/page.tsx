import Link from "next/link";
import { resolveInvoice } from "@/app/actions";
import { formatMoney } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Invoice = { id: string; tenant_id: string; cycle: string; amount_minor: number; currency: string; status: string; created_at: string };

export default async function AdminInvoices({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { error, saved } = await searchParams;
  const held = await authed<Invoice[]>("/admin/invoices?status=review");
  return (
    <main style={page}>
      <h1>Invoices waiting for review</h1>
      <p style={{ color: "#555" }}>
        M-Pesa money may have moved but could not be matched automatically (different amount, a repeated receipt, or no answer from Safaricom).
        Check the M-Pesa statement, then confirm with the transaction code or reject.
      </p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      {!held.ok ? <div role="alert" style={errorBox}>{held.message}</div> : null}
      {held.ok && held.data.length === 0 ? <p>Nothing is waiting.</p> : null}
      {held.ok && held.data.map((i) => (
        <div key={i.id} style={card}>
          <strong>{formatMoney(i.amount_minor, i.currency)}</strong> · {i.cycle} · created {i.created_at.slice(0, 10)} ·{" "}
          <Link href={`/admin/tenants/${i.tenant_id}`}>store</Link>
          <form action={resolveInvoice} style={{ marginTop: ".5rem" }}>
            <input type="hidden" name="invoice_id" value={i.id} />
            <label htmlFor={`r-${i.id}`}>M-Pesa transaction code from the statement</label>
            <input id={`r-${i.id}`} name="receipt" maxLength={32} style={field} />
            <button type="submit" name="action" value="confirm" style={button}>Confirm payment</button>{" "}
            <button type="submit" name="action" value="reject" style={buttonQuiet}>Reject (reopen invoice)</button>
          </form>
        </div>
      ))}
    </main>
  );
}
