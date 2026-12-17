import Link from "next/link";
import { notFound } from "next/navigation";
import { removeShopPage, saveShopPage } from "@/app/actions";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Item = { key: string; label: string; page: { title: string; intro: string; sections: unknown[]; cta?: unknown } | null };
const STARTER = { title: "", intro: "", sections: [{ heading: "", body: "", bullets: [] }] };

export default async function ShopPages({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ key?: string; error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { key, error, saved } = await searchParams;
  const r = await authed<{ pages: Item[] }>(`/tenants/${tenantId}/storefront/pages`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const items = r.data.pages;
  const chosen = items.find((i) => i.key === key) ?? items[0];
  if (!chosen) notFound(); // the API always lists the fixed set of pages, so this is only a guard
  const starter = { ...STARTER, title: chosen.label };
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Shop pages</h1>
      <p>Write the pages shoppers read: about you, shipping, returns, privacy and terms. A page only appears on your shop once you save it. Plain text only.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}
      <p>{items.map((i) => <span key={i.key}><Link href={`/dashboard/${tenantId}/pages?key=${i.key}`} style={i.key === chosen.key ? { fontWeight: 700 } : undefined}>{i.label}{i.page ? " ✓" : ""}</Link>{" · "}</span>)}</p>
      <form action={saveShopPage} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <input type="hidden" name="key" value={chosen.key} />
        <label htmlFor="json">{chosen.label} (JSON: title, intro, sections [heading, body, bullets])</label>
        <textarea id="json" name="json" rows={18} defaultValue={JSON.stringify(chosen.page ?? starter, null, 2)} style={{ ...field, fontFamily: "monospace" }} />
        <button type="submit" style={button}>{chosen.page ? "Save page" : "Publish page"}</button>
      </form>
      {chosen.page ? (
        <form action={removeShopPage}>
          <input type="hidden" name="tenant_id" value={tenantId} />
          <input type="hidden" name="key" value={chosen.key} />
          <button type="submit" style={buttonQuiet}>Remove this page</button>
        </form>
      ) : null}
      <p style={{ color: "#555" }}>Privacy and terms pages are legal documents. Have them reviewed before you rely on them.</p>
    </main>
  );
}
