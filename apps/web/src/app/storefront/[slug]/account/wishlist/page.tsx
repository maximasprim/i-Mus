import Link from "next/link";
import { setWishlist } from "@/app/storefront/account-actions";
import { formatMoney, type Product } from "@/lib/api";
import { asShopper, requireShopper } from "@/lib/shopper";
import { accountText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { buttonQuiet, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Wishlist() {
  const t = accountText(await getLang());
  await requireShopper();
  const r = await asShopper<Product[]>("/storefront/account/wishlist");
  const items = r.ok ? r.data : [];
  return (
    <main style={page}>
      <p><Link href="/account">{t.backToAccount}</Link></p>
      <h1>{t.wishlist}</h1>
      {items.length === 0 ? <p>{t.wishlistEmpty}</p> : (
        <ul style={{ display: "grid", gap: "1rem", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", padding: 0, listStyle: "none" }}>
          {items.map((p) => (
            <li key={p.id} style={{ border: "1px solid #ddd", borderRadius: 8, padding: "1rem" }}>
              {p.images[0] ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={`/media/${p.images[0].id}`} alt={p.images[0].alt_text || p.name} loading="lazy" style={{ width: "100%", height: 140, objectFit: "cover", borderRadius: 6, marginBottom: ".5rem" }} />
              ) : null}
              <h2 style={{ fontSize: "1rem", margin: "0 0 .25rem" }}><Link href={`/products/${p.slug}`} style={{ color: "inherit" }}>{p.name}</Link></h2>
              <p style={{ margin: "0 0 .5rem" }}>{formatMoney(p.price_minor, p.currency)}</p>
              <form action={setWishlist}>
                <input type="hidden" name="slug" value={p.slug} />
                <input type="hidden" name="on" value="0" />
                <input type="hidden" name="next" value="/account/wishlist" />
                <button type="submit" style={{ ...buttonQuiet, padding: ".3rem .7rem" }}>{t.removeFromWishlist}</button>
              </form>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
