import { headers } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";
import { applyAsVendor } from "@/app/storefront/actions";
import { storefrontCall } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function Sell({ searchParams }: { searchParams: Promise<{ error?: string; sent?: string }> }) {
  const { error, sent } = await searchParams;
  const host = (await headers()).get("host") ?? "";
  // Only shops on a marketplace plan answer this; others 404 and so does this page.
  const probe = await storefrontCall<{ vendors: unknown[] }>(host, "/storefront/vendors", { method: "GET" });
  if (!probe.ok) notFound();
  const box = { display: "block", width: "100%", padding: ".6rem", margin: ".25rem 0 .9rem", font: "inherit" } as const;
  return (
    <main style={{ maxWidth: 620, margin: "0 auto", padding: "2rem 1.25rem" }}>
      <p><Link href="/">← Back to the shop</Link></p>
      <h1>Sell with us</h1>
      {sent ? <div role="status" style={{ background: "#e8f5e9", padding: ".75rem 1rem", borderRadius: 6 }}>Thank you. We will review your application and contact you.</div> : (
        <form action={applyAsVendor}>
          {error ? <div role="alert" style={{ background: "#fdecea", padding: ".75rem 1rem", borderRadius: 6, marginBottom: "1rem" }}>{error}</div> : null}
          <label htmlFor="name">Business name</label>
          <input id="name" name="name" required minLength={2} maxLength={120} style={box} />
          <label htmlFor="slug">Your shop address (letters, numbers, hyphens)</label>
          <input id="slug" name="slug" required minLength={3} maxLength={40} style={box} />
          <label htmlFor="contact_email">Email</label>
          <input id="contact_email" name="contact_email" type="email" required style={box} />
          <label htmlFor="contact_phone">Phone (optional)</label>
          <input id="contact_phone" name="contact_phone" inputMode="tel" style={box} />
          <label htmlFor="description">What do you sell?</label>
          <textarea id="description" name="description" rows={4} maxLength={1000} style={box} />
          <button type="submit" style={{ padding: ".7rem 1.2rem", border: 0, borderRadius: 6, background: "#14532d", color: "#fff", fontSize: "1rem" }}>Apply</button>
        </form>
      )}
    </main>
  );
}
