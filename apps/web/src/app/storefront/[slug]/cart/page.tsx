import Link from "next/link";
import { headers } from "next/headers";
import { updateCart } from "@/app/storefront/actions";
import { fetchStorefrontProduct, formatMoney, type Product } from "@/lib/api";
import { shopText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { parseKey, readCart } from "@/lib/cart";
import { button, buttonQuiet, card, errorBox, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function CartPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const host = (await headers()).get("host") ?? "";
  const t = shopText(await getLang());
  const cart = await readCart();
  const found = await Promise.all(Object.entries(cart).map(async ([key, qty]) => {
    const { slug, options } = parseKey(key);
    const product = await fetchStorefrontProduct(host, slug);
    // With variants, the price and availability are the chosen variant's; a choice that no longer exists counts as gone.
    const variants = product?.variants ?? [];
    const variant = options ? variants.find((v) => Object.entries(options).every(([k, val]) => v.options[k]?.toLowerCase() === val.toLowerCase()) && Object.keys(v.options).length === Object.keys(options).length) : undefined;
    const usable = product !== null && (variants.length === 0 ? options === null : variant !== undefined);
    return { key, slug, qty, product: usable ? product : null, unit: variant ? variant.price_minor : product?.price_minor ?? 0, label: variant?.label ?? null };
  }));
  type Line = { key: string; slug: string; qty: number; product: Product; unit: number; label: string | null };
  const lines = found.filter((f): f is Line => f.product !== null);
  const gone = found.filter((f) => f.product === null);
  const currency = lines[0]?.product.currency ?? "KES";
  const subtotal = lines.reduce((sum, l) => sum + l.unit * l.qty, 0);

  return (
    <main style={page}>
      <p><Link href="/">{t.keepShopping}</Link></p>
      <h1>{t.yourCart}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {gone.length > 0 ? (
        <div role="alert" style={errorBox}>
          {t.gone(gone.map((g) => g.slug).join(", "), gone.length !== 1)}
          {gone.map((g) => (
            <form key={g.key} action={updateCart} style={{ display: "inline", marginLeft: ".5rem" }}>
              <input type="hidden" name="key" value={g.key} />
              <input type="hidden" name="quantity" value="0" />
              <button type="submit" style={buttonQuiet}>{t.remove(g.slug)}</button>
            </form>
          ))}
        </div>
      ) : null}
      {found.length === 0 ? <p>{t.empty}</p> : null}
      {lines.map(({ key, qty, product, unit, label }) => (
        <div key={key} style={{ ...card, display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center" }}>
          <div>
            <strong>{product.name}</strong>{label ? <> ({label})</> : null}
            <div>{formatMoney(unit, product.currency)} {t.each}</div>
          </div>
          <form action={updateCart} style={{ display: "flex", gap: ".5rem", alignItems: "center" }}>
            <input type="hidden" name="key" value={key} />
            <input type="number" name="quantity" defaultValue={qty} min={0} max={1000} aria-label={t.qtyOf(`${product.name}${label ? ` (${label})` : ""}`)} style={{ width: "4.5rem", padding: ".4rem" }} />
            <button type="submit" style={buttonQuiet}>{t.update}</button>
          </form>
          <div style={{ minWidth: "7rem", textAlign: "right" }}>{formatMoney(unit * qty, product.currency)}</div>
        </div>
      ))}
      {lines.length > 0 ? (
        <>
          <p><strong>{t.subtotal}: {formatMoney(subtotal, currency)}</strong></p>
          <p style={{ color: "#555" }}>{t.taxNote}</p>
          {gone.length === 0 ? <Link href="/checkout"><span style={{ ...button, display: "inline-block" }}>{t.checkout}</span></Link> : null}
        </>
      ) : null}
    </main>
  );
}
