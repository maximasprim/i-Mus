import type { Metadata } from "next";
import { headers } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";
import { addToCart } from "@/app/storefront/actions";
import { setWishlist } from "@/app/storefront/account-actions";
import { asShopper, shopperToken } from "@/lib/shopper";
import ProductReviews, { type ReviewData } from "@/components/product-reviews";
import Stars from "@/components/stars";
import { accountText, shopText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { fetchStorefrontProduct, fetchStorefrontTheme, formatMoney } from "@/lib/api";

export const dynamic = "force-dynamic";

const plain = (s: string, n: number) => s.replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim().slice(0, n);

export async function generateMetadata({ params }: { params: Promise<{ productSlug: string }> }): Promise<Metadata> {
  const { productSlug } = await params;
  const host = (await headers()).get("host") ?? "";
  const p = await fetchStorefrontProduct(host, productSlug);
  if (!p) return { title: shopText(await getLang()).notFound };
  const theme = await fetchStorefrontTheme(host);
  const title = (p.seo_title || p.name).slice(0, 70);
  const description = (p.seo_description || plain(p.description, 160)) || undefined;
  return {
    title: `${title} | ${theme.title}`, description, keywords: p.keywords && p.keywords.length > 0 ? p.keywords : undefined,
    openGraph: { type: "website", title, description, images: p.images[0] ? [`/media/${p.images[0].id}`] : undefined },
  };
}

export default async function ProductPage({ params, searchParams }: { params: Promise<{ productSlug: string }>; searchParams: Promise<{ review_sort?: string; review_error?: string; review_saved?: string }> }) {
  const { productSlug } = await params;
  const sp = await searchParams;
  const host = (await headers()).get("host") ?? "";
  const p = await fetchStorefrontProduct(host, productSlug);
  if (!p) notFound();
  const lang = await getLang();
  const t = shopText(lang);
  const a = accountText(lang);
  const signedIn = Boolean(await shopperToken());
  const wished = signedIn ? await asShopper<string[]>("/storefront/account/wishlist/slugs") : null;
  const saved = wished?.ok === true && wished.data.includes(p.slug);
  const rv = await asShopper<ReviewData>(`/storefront/products/${p.slug}/reviews?sort=${encodeURIComponent(sp.review_sort ?? "")}`);
  const from = (p.variants ?? []).length > 0 ? Math.min(...p.variants!.map((v) => v.price_minor)) : p.price_minor;
  return (
    <main style={{ maxWidth: 900, margin: "0 auto", padding: "2rem 1.25rem" }}>
      <p><Link href="/">{t.allProducts}</Link></p>
      <div style={{ display: "grid", gap: "1.5rem", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))" }}>
        <div>
          {p.images.map((im) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img key={im.id} src={`/media/${im.id}`} alt={im.alt_text || p.name} loading="lazy" style={{ width: "100%", borderRadius: 8, marginBottom: ".5rem" }} />
          ))}
        </div>
        <div>
          <h1 style={{ marginTop: 0 }}>{p.name}</h1>
          {p.vendor_name ? <p style={{ color: "#555" }}>{t.soldBy(p.vendor_name)}</p> : null}
          <p style={{ fontSize: "1.4rem" }}>{(p.variants ?? []).length > 0 && new Set(p.variants!.map((v) => v.price_minor)).size > 1 ? t.from : ""}{formatMoney(from, p.currency)}
            {p.compare_at_price_minor && (p.variants ?? []).length === 0 ? <> <s style={{ color: "#777", fontSize: "1rem" }} aria-label={`${a.wasPrice} ${formatMoney(p.compare_at_price_minor, p.currency)}`}>{formatMoney(p.compare_at_price_minor, p.currency)}</s> {p.discount_percent ? <strong style={{ color: "#b91c1c", fontSize: "1rem" }}>{a.savePct(p.discount_percent)}</strong> : null}</> : null}
          </p>
          {rv.ok && rv.data.summary.count > 0 && rv.data.summary.average !== null ? (
            <p style={{ margin: ".25rem 0" }}><Stars value={rv.data.summary.average} label={a.outOf5(rv.data.summary.average)} /> <a href="#reviews">{rv.data.summary.average.toFixed(1)} · {a.ratingsCount(rv.data.summary.count)}</a></p>
          ) : null}
          <p style={{ whiteSpace: "pre-line" }}>{p.description}</p>
          {p.brand || p.manufacturer || p.weight_grams || p.length_mm || p.barcode ? (
            <dl style={{ margin: ".5rem 0", color: "#555" }} aria-label={a.specs}>
              {p.brand ? <><dt style={{ display: "inline" }}>{a.brand}: </dt><dd style={{ display: "inline", margin: 0 }}>{p.brand}</dd><br /></> : null}
              {p.manufacturer ? <><dt style={{ display: "inline" }}>{a.manufacturer}: </dt><dd style={{ display: "inline", margin: 0 }}>{p.manufacturer}</dd><br /></> : null}
              {p.weight_grams ? <><dt style={{ display: "inline" }}>{a.weight}: </dt><dd style={{ display: "inline", margin: 0 }}>{p.weight_grams >= 1000 ? `${p.weight_grams / 1000} kg` : `${p.weight_grams} g`}</dd><br /></> : null}
              {p.length_mm && p.width_mm && p.height_mm ? <><dt style={{ display: "inline" }}>{a.size}: </dt><dd style={{ display: "inline", margin: 0 }}>{p.length_mm / 10} × {p.width_mm / 10} × {p.height_mm / 10} cm</dd><br /></> : null}
              {p.barcode ? <><dt style={{ display: "inline" }}>{a.barcode}: </dt><dd style={{ display: "inline", margin: 0 }}>{p.barcode}</dd></> : null}
            </dl>
          ) : null}
          {Object.entries(p.attributes).map(([k, v]) => <p key={k} style={{ margin: ".25rem 0", color: "#555" }}>{k.replace(/_/g, " ")}: {String(v)}</p>)}
          {p.tags && p.tags.length > 0 ? <p style={{ color: "#555" }}>{t.tags}: {p.tags.join(", ")}</p> : null}
          <form action={addToCart} style={{ marginTop: "1rem", display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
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
          <form action={setWishlist} style={{ marginTop: ".75rem" }}>
            <input type="hidden" name="slug" value={p.slug} />
            <input type="hidden" name="on" value={saved ? "0" : "1"} />
            <input type="hidden" name="next" value={`/products/${p.slug}`} />
            <button type="submit" aria-pressed={saved} style={{ padding: ".35rem .7rem", background: "transparent", border: "1px solid #888", borderRadius: 6, cursor: "pointer" }}>
              {saved ? a.saved2 : signedIn ? a.saveForLater : a.signInToSave}
            </button>
          </form>
        </div>
      </div>
      {rv.ok ? <ProductReviews slug={p.slug} data={rv.data} lang={lang} signedIn={signedIn} error={sp.review_error} saved={sp.review_saved === "1"} /> : null}
    </main>
  );
}
