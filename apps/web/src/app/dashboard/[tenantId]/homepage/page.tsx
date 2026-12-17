import Link from "next/link";
import { notFound } from "next/navigation";
import { applyStoreTemplate, removeShopImage, saveHomepage, uploadShopImage } from "@/app/actions";
import HomepageDesigner from "@/components/homepage-designer";
import type { Layout } from "@/lib/api";
import { authed } from "@/lib/session";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

type Data = { layout: Omit<Layout, "images">; templates: { key: string; label: string; about: string }[]; images: string[]; image_slots: Record<string, { label: string; max_kb: number }> };

export default async function Homepage({ params, searchParams }: { params: Promise<{ tenantId: string }>; searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { tenantId } = await params;
  const { error, saved } = await searchParams;
  const r = await authed<Data>(`/tenants/${tenantId}/storefront/layout`);
  if (!r.ok) {
    if (r.status === 404 || r.status === 403) notFound();
    return <main style={page}><div role="alert" style={errorBox}>{r.message}</div></main>;
  }
  const { layout, templates, images, image_slots } = r.data;
  const th = await authed<{ theme: { accent: string; title: string } }>(`/tenants/${tenantId}/storefront/theme`);
  const accent = th.ok && /^#[0-9a-fA-F]{6}$/.test(th.data.theme.accent) ? th.data.theme.accent : "#1a56db";
  const shopName = th.ok && th.data.theme.title ? th.data.theme.title : "Your shop";
  const slots: (Layout["sections"][number] | undefined)[] = [...layout.sections, ...Array(8).fill(undefined)].slice(0, 8);
  const nav = [...layout.nav, ...Array(6).fill({ label: "", href: "" })].slice(0, 6);
  const foot = [...layout.footer_links, ...Array(8).fill({ label: "", href: "" })].slice(0, 8);
  return (
    <main style={page}>
      <p><Link href={`/dashboard/${tenantId}`}>← Store setup</Link></p>
      <h1>Homepage and menus</h1>
      <p>Start from a template, then change the words, buttons and menus. There is no custom code, which keeps checkout safe. After saving, open your shop in another tab to see the result.</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>Saved.</div> : null}

      <section style={card}>
        <h2 style={{ fontSize: "1.1rem" }}>Start from a template</h2>
        <p>Choosing one replaces your look and homepage. Your shop name, announcement and footer text are kept.</p>
        {templates.map((t) => (
          <form key={t.key} action={applyStoreTemplate} style={{ marginBottom: ".5rem" }}>
            <input type="hidden" name="tenant_id" value={tenantId} />
            <input type="hidden" name="template" value={t.key} />
            <strong>{t.label}</strong>: {t.about} <button type="submit" style={buttonQuiet}>Use this</button>
          </form>
        ))}
      </section>

      <section style={card}>
        <h2 style={{ fontSize: "1.1rem" }}>Pictures</h2>
        {Object.entries(image_slots).map(([kind, spec]) => (
          <div key={kind} style={{ marginBottom: "1rem" }}>
            <strong>{spec.label}</strong> (at most {spec.max_kb} KB)
            {images.includes(kind) ? <p><img src={`/dashboard/${tenantId}/homepage/image/${kind}`} alt={`Current ${kind}`} style={{ maxHeight: 80, maxWidth: "100%" }} /></p> : <p>None yet.</p>}
            <form action={uploadShopImage} encType="multipart/form-data">
              <input type="hidden" name="tenant_id" value={tenantId} />
              <input type="hidden" name="kind" value={kind} />
              <input name="image" type="file" accept="image/png,image/jpeg,image/webp,image/gif" required aria-label={`Upload ${kind}`} style={field} />
              <button type="submit" style={button}>{images.includes(kind) ? "Replace" : "Upload"}</button>
            </form>
            {images.includes(kind) ? (
              <form action={removeShopImage} style={{ marginTop: ".5rem" }}>
                <input type="hidden" name="tenant_id" value={tenantId} />
                <input type="hidden" name="kind" value={kind} />
                <button type="submit" style={buttonQuiet}>Remove</button>
              </form>
            ) : null}
          </div>
        ))}
      </section>

      <form id="homepage-form" action={saveHomepage} style={card}>
        <input type="hidden" name="tenant_id" value={tenantId} />
        <h2 style={{ fontSize: "1.1rem" }}>Banner at the top of the homepage</h2>
        <label htmlFor="hero_headline">Headline (leave empty for no banner)</label>
        <input id="hero_headline" name="hero_headline" maxLength={80} defaultValue={layout.hero?.headline ?? ""} style={field} />
        <label htmlFor="hero_subline">Text under the headline</label>
        <input id="hero_subline" name="hero_subline" maxLength={200} defaultValue={layout.hero?.subline ?? ""} style={field} />
        <label htmlFor="hero_button_label">Button label</label>
        <input id="hero_button_label" name="hero_button_label" maxLength={30} defaultValue={layout.hero?.button_label ?? ""} style={field} />
        <label htmlFor="hero_button_href">Button link (like /products/my-product or https://...)</label>
        <input id="hero_button_href" name="hero_button_href" defaultValue={layout.hero?.button_href ?? ""} style={field} />

        <h2 style={{ fontSize: "1.1rem" }}>Sections below the banner</h2>
        <p>Up to 8 sections, shown in the order of the numbers (drag a section by its handle, use the arrows, or change a number; leave the type on "Not used" to remove it). Fill in only the boxes that belong to the type you chose.</p>
        <div data-sections>
        {slots.map((sec, i) => (
          <fieldset key={i} data-slot={i} style={{ border: "1px solid #d9d9d9", borderRadius: 6, marginBottom: ".75rem", padding: ".75rem" }}>
            <legend>Section {i + 1}</legend>
            <div data-handle-bar hidden style={{ marginBottom: ".5rem" }}>
              <span data-drag draggable="true" role="img" aria-label="Drag to move this section" title="Drag to move" style={{ cursor: "grab", padding: ".2rem .5rem", border: "1px solid #d9d9d9", borderRadius: 4, marginRight: ".5rem" }}>⠿ Drag</span>
              <button type="button" data-up style={buttonQuiet} aria-label={`Move section ${i + 1} up`}>↑</button>{" "}
              <button type="button" data-down style={buttonQuiet} aria-label={`Move section ${i + 1} down`}>↓</button>
            </div>
            <div style={{ display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
              <label>Order <input name={`sec_order_${i}`} type="number" min={1} max={8} defaultValue={i + 1} style={{ ...field, width: "4.5rem" }} /></label>
              <label>Type{" "}
                <select name={`sec_type_${i}`} defaultValue={sec?.type ?? ""} style={field}>
                  <option value="">Not used</option>
                  <option value="all_products">All products</option>
                  <option value="featured_products">Chosen products</option>
                  <option value="banner">Message bar</option>
                  <option value="text">Heading and text</option>
                </select>
              </label>
            </div>
            <label htmlFor={`sec_title_${i}`}>Heading (products and text sections)</label>
            <input id={`sec_title_${i}`} name={`sec_title_${i}`} maxLength={80} defaultValue={sec ? ("title" in sec ? sec.title : sec.type === "text" ? sec.heading : "") : ""} style={field} />
            <label htmlFor={`sec_slugs_${i}`}>Product addresses for "Chosen products", separated by commas (the last part of each product's web address, up to 12)</label>
            <input id={`sec_slugs_${i}`} name={`sec_slugs_${i}`} defaultValue={sec?.type === "featured_products" ? sec.product_slugs.join(", ") : ""} style={field} />
            <label htmlFor={`sec_body_${i}`}>Message ("Message bar") or paragraph ("Heading and text")</label>
            <textarea id={`sec_body_${i}`} name={`sec_body_${i}`} rows={2} defaultValue={sec ? (sec.type === "banner" ? sec.text : sec.type === "text" ? sec.body : "") : ""} style={field} />
            <div style={{ display: "flex", gap: ".5rem" }}>
              <input name={`sec_label_${i}`} placeholder="Link label (message bar)" aria-label={`Section ${i + 1} link label`} defaultValue={sec?.type === "banner" ? sec.label : ""} style={field} />
              <input name={`sec_href_${i}`} placeholder="Link (message bar)" aria-label={`Section ${i + 1} link`} defaultValue={sec?.type === "banner" ? sec.href : ""} style={field} />
            </div>
          </fieldset>
        ))}
        </div>

        <h2 style={{ fontSize: "1.1rem" }}>Menu (up to 6 links)</h2>
        {nav.map((n, i) => (
          <div key={i} style={{ display: "flex", gap: ".5rem" }}>
            <input name={`nav_label_${i}`} placeholder="Label" aria-label={`Menu label ${i + 1}`} maxLength={24} defaultValue={n.label} style={field} />
            <input name={`nav_href_${i}`} placeholder="/pages/about" aria-label={`Menu link ${i + 1}`} defaultValue={n.href} style={field} />
          </div>
        ))}
        <h2 style={{ fontSize: "1.1rem" }}>Footer links (up to 8)</h2>
        {foot.map((n, i) => (
          <div key={i} style={{ display: "flex", gap: ".5rem" }}>
            <input name={`footer_label_${i}`} placeholder="Label" aria-label={`Footer label ${i + 1}`} maxLength={24} defaultValue={n.label} style={field} />
            <input name={`footer_href_${i}`} placeholder="/pages/returns" aria-label={`Footer link ${i + 1}`} defaultValue={n.href} style={field} />
          </div>
        ))}

        <h2 style={{ fontSize: "1.1rem" }}>Search and sharing text for the homepage</h2>
        <label htmlFor="seo_title">Title (up to 70 characters)</label>
        <input id="seo_title" name="seo_title" maxLength={70} defaultValue={layout.seo_title} style={field} />
        <label htmlFor="seo_description">Description (up to 160 characters)</label>
        <input id="seo_description" name="seo_description" maxLength={160} defaultValue={layout.seo_description} style={field} />
        <button type="submit" style={button}>Save homepage</button>
      </form>
      <HomepageDesigner formId="homepage-form" slots={8} accent={accent} shopName={shopName} />
    </main>
  );
}
