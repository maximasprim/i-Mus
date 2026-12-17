import { headers } from "next/headers";
import { notFound } from "next/navigation";
import Link from "next/link";
import { addToCart } from "@/app/storefront/actions";
import ShopLink from "@/components/shop-link";
import { fetchStorefrontLayout, fetchStorefrontAssistantEnabled, fetchStorefrontSupportEnabled, fetchStorefrontProducts, fetchStorefrontTheme, formatMoney } from "@/lib/api";
import AssistantBox from "./assistant-box";
import SupportBox from "./support-box";
import { shopText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { cartCount, readCart } from "@/lib/cart";

export const dynamic = "force-dynamic";

export default async function StorefrontHome() {
  // The middleware rewrote the URL; the original hostname is still in the Host header.
  const host = (await headers()).get("host") ?? "";
  const t = shopText(await getLang());
  const layout = await fetchStorefrontLayout(host);
  const featuredSlugs = layout.sections.flatMap((sec) => (sec.type === "featured_products" ? sec.product_slugs : []));
  const [page, featuredPage, theme, assistant, support] = await Promise.all([
    fetchStorefrontProducts(host), featuredSlugs.length > 0 ? fetchStorefrontProducts(host, featuredSlugs) : Promise.resolve(null),
    fetchStorefrontTheme(host), fetchStorefrontAssistantEnabled(host), fetchStorefrontSupportEnabled(host),
  ]);
  if (!page) notFound();
  const count = cartCount(await readCart());
  const grid = (items: typeof page.items) => (
    <ul style={{ display: "grid", gap: "1rem", gridTemplateColumns: `repeat(auto-fill, minmax(${theme.grid_columns === 2 ? 320 : theme.grid_columns === 4 ? 200 : 250}px, 1fr))`, padding: 0, listStyle: "none" }}>
          {items.map((p) => (
            <li key={p.id} style={{ border: "1px solid #ddd", borderRadius: 8, padding: "1rem" }}>
              {p.images[0] ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={`/media/${p.images[0].id}`} alt={p.images[0].alt_text || p.name} loading="lazy" style={{ width: "100%", height: 160, objectFit: "cover", borderRadius: 6, marginBottom: ".5rem" }} />
              ) : null}
              <h2 style={{ fontSize: "1.05rem", margin: "0 0 .25rem" }}><Link href={`/products/${p.slug}`} style={{ color: "inherit" }}>{p.name}</Link></h2>
              <p style={{ margin: 0 }}>
                {(p.variants ?? []).length > 0 && new Set(p.variants!.map((v) => v.price_minor)).size > 1 ? t.from : ""}
                {formatMoney((p.variants ?? []).length > 0 ? Math.min(...p.variants!.map((v) => v.price_minor)) : p.price_minor, p.currency)}
              </p>
              {Object.entries(p.attributes).map(([k, v]) => (
                <p key={k} style={{ margin: ".25rem 0 0", fontSize: ".85rem", color: "#555" }}>
                  {k.replace(/_/g, " ")}: {String(v)}
                </p>
              ))}
              <form action={addToCart} style={{ marginTop: ".75rem", display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
                <input type="hidden" name="slug" value={p.slug} />
                {Object.entries(p.option_matrix ?? {}).map(([name, values]) => (
                  <select key={name} name={`opt_${name}`} required aria-label={name} defaultValue="" style={{ padding: ".4rem" }}>
                    <option value="" disabled>{name}…</option>
                    {values.map((v) => <option key={v} value={v}>{v}</option>)}
                  </select>
                ))}
                <input type="number" name="quantity" defaultValue={1} min={1} max={1000} aria-label={t.qtyOf(p.name)} style={{ width: "4.5rem", padding: ".4rem" }} />
                <button type="submit" style={{ padding: ".45rem .8rem" }}>{t.addToCart}</button>
              </form>
            </li>
          ))}
        </ul>
  );


  return (
    <main style={{ maxWidth: 1100, margin: "0 auto", padding: "2rem 1.25rem" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <h1>{theme.title}</h1>
        <Link href="/cart">{t.cart(count)}</Link>
      </header>
      {theme.tagline ? <p style={{ marginTop: 0, color: "#555" }}>{theme.tagline}</p> : null}
      {layout.hero ? (
        <section aria-label={t.welcome} style={{ position: "relative", textAlign: "center", padding: "3rem 1rem", margin: "1rem 0", borderRadius: 8, overflow: "hidden", background: layout.images.includes("hero") ? `linear-gradient(rgba(0,0,0,.45),rgba(0,0,0,.45)), url(/images/hero) center/cover` : theme.accent, color: "#fff" }}>
          <h2 style={{ margin: 0, fontSize: "2rem" }}>{layout.hero.headline}</h2>
          {layout.hero.subline ? <p style={{ fontSize: "1.1rem" }}>{layout.hero.subline}</p> : null}
          {layout.hero.button_label && layout.hero.button_href ? <p><ShopLink href={layout.hero.button_href} style={{ display: "inline-block", background: "#fff", color: "#111", padding: ".6rem 1.2rem", borderRadius: 6, textDecoration: "none" }}>{layout.hero.button_label}</ShopLink></p> : null}
        </section>
      ) : null}
      {assistant ? <AssistantBox /> : null}
      {support ? <SupportBox /> : null}
      {(layout.sections.length > 0 ? layout.sections : [{ type: "all_products", title: "" } as const]).map((sec, i) => {
        if (sec.type === "all_products") {
          return (
            <section key={i}>
              {sec.title ? <h2>{sec.title}</h2> : null}
              {page.items.length === 0 ? <p>{t.noProducts}</p> : grid(page.items)}
            </section>
          );
        }
        if (sec.type === "featured_products") {
          const picked = sec.product_slugs.map((slug) => featuredPage?.items.find((p) => p.slug === slug)).filter((p): p is (typeof page.items)[number] => Boolean(p));
          return picked.length === 0 ? null : <section key={i}>{sec.title ? <h2>{sec.title}</h2> : null}{grid(picked)}</section>;
        }
        if (sec.type === "banner") {
          return (
            <aside key={i} role="note" style={{ background: "#f3f4f6", borderRadius: 8, padding: "1rem", margin: "1rem 0", textAlign: "center" }}>
              {sec.text} {sec.label && sec.href ? <ShopLink href={sec.href}>{sec.label}</ShopLink> : null}
            </aside>
          );
        }
        return <section key={i}>{sec.heading ? <h2>{sec.heading}</h2> : null}{sec.body ? <p style={{ whiteSpace: "pre-line" }}>{sec.body}</p> : null}</section>;
      })}
    </main>
  );
}
