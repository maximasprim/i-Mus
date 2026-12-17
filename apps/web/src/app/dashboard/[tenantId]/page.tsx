import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { publishStore, saveProfile, unpublishStore } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Onboarding = {
  checklist: { key: string; label: string; required: boolean; done: boolean }[];
  ready_to_publish: boolean;
  published: boolean;
};

const MENU: { title: string; links: [string, string][] }[] = [
  { title: "Products and stock", links: [["catalog", "Categories and attributes"], ["products", "Products"], ["inventory", "Inventory"], ["purchasing", "Purchasing"], ["promotions", "Discount codes"]] },
  { title: "Selling", links: [["orders", "Orders"], ["customers", "Customers"], ["disputes", "Order problems"], ["reviews", "Reviews"], ["support", "Customer help"], ["marketing", "Marketing drafts"], ["shipping", "Shipping"]] },
  { title: "Numbers and checks", links: [["unpaid", "Unpaid orders"], ["loyalty", "Rewards and referrals"], ["privacy", "Customer data"], ["reports", "Reports"], ["reports/more", "More reports"], ["margins", "Margins"], ["copilot", "Copilot"], ["risk", "Risk checks"]] },
  { title: "Marketplace", links: [["vendors", "Sellers"], ["vendors/statements", "Statements"], ["vendors/payouts", "Payouts"], ["vendor-orders", "Seller orders"], ["vendors/performance", "Performance"]] },
  { title: "Your shop's look", links: [["theme", "Storefront look"], ["homepage", "Homepage and menus"], ["pages", "Shop pages"], ["billing", "Subscription"], ["webhooks", "Webhooks"]] },
];

export default async function TenantSetup({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string }>;
  searchParams: Promise<{ error?: string; saved?: string }>;
}) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Onboarding>(`/tenants/${tenantId}/onboarding`);
  if (!r.ok) {
    if (r.status === 403) {
      // A marketplace seller's login has no shop-setup permission; send them to their own screen.
      const seller = await authed(`/tenants/${tenantId}/seller/me`);
      if (seller.ok) redirect(`/dashboard/${tenantId}/seller`);
    }
    if (r.status === 404 || r.status === 422) notFound();
    return (
      <main style={page}>
        <div role="alert" style={errorBox}>{r.message}</div>
      </main>
    );
  }
  const o = r.data;

  return (
    <main style={page}>
      <p><Link href="/dashboard">← All stores</Link></p>
      <h1>Set up your store</h1>
      <nav aria-label="Store sections" className="menu-grid">
        {MENU.map((g) => (
          <div key={g.title} className="menu-group">
            <h2>{g.title}</h2>
            <ul>{g.links.map(([path, label]) => <li key={path}><Link href={`/dashboard/${tenantId}/${path}`}>{label}</Link></li>)}</ul>
          </div>
        ))}
      </nav>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <section style={card} aria-labelledby="checklist">
        <h2 id="checklist" style={{ marginTop: 0 }}>Checklist</h2>
        <ul style={{ paddingLeft: "1.2rem" }}>
          {o.checklist.map((c) => (
            <li key={c.key}>
              {c.done ? "Done: " : "To do: "}
              {c.label}
              {c.key === "products" && !c.done ? <> — <Link href={`/dashboard/${tenantId}/products`}>add products</Link></> : null}
            </li>
          ))}
        </ul>
        {o.published ? (
          <form action={unpublishStore}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <p>Your store is live.</p>
            <button type="submit" style={buttonQuiet}>Take offline</button>
          </form>
        ) : (
          <form action={publishStore}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <button type="submit" style={button} disabled={!o.ready_to_publish}>Publish store</button>
            {!o.ready_to_publish ? <span style={{ marginLeft: ".75rem", color: "#555" }}>Finish the items above first.</span> : null}
          </form>
        )}
      </section>

      <section style={card} aria-labelledby="profile">
        <h2 id="profile" style={{ marginTop: 0 }}>Business details</h2>
        <form action={saveProfile}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <label htmlFor="business_type">Business type</label>
          <input id="business_type" name="business_type" required minLength={2} maxLength={60} placeholder="e.g. agriculture, footwear, electronics" style={field} />
          <label htmlFor="contact_email">Contact email</label>
          <input id="contact_email" name="contact_email" type="email" required style={field} />
          <label htmlFor="contact_phone">Contact phone (Kenyan mobile)</label>
          <input id="contact_phone" name="contact_phone" inputMode="tel" required placeholder="0712 345 678" style={field} />
          <label htmlFor="county">County</label>
          <input id="county" name="county" required minLength={2} maxLength={60} style={field} />
          <label htmlFor="town">Town (optional)</label>
          <input id="town" name="town" maxLength={60} style={field} />
          <label htmlFor="currency">Currency</label>
          <select id="currency" name="currency" defaultValue="KES" style={field}>
            <option>KES</option>
            <option>USD</option>
            <option>UGX</option>
            <option>TZS</option>
          </select>
          <label htmlFor="tax_percent">Sales tax rate (%)</label>
          <input id="tax_percent" name="tax_percent" inputMode="decimal" defaultValue="0" style={field} />
          <button type="submit" style={button}>Save details</button>
        </form>
      </section>
    </main>
  );
}
