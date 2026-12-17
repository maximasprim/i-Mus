import Link from "next/link";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { placeOrder } from "@/app/storefront/actions";
import { formatMoney, fetchStorefrontShipping } from "@/lib/api";
import { shopText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { cartCount, readCart } from "@/lib/cart";
import { asShopper, maybeShopper, type ShopperAddress } from "@/lib/shopper";
import { button, card, errorBox, field, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Checkout({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const t = shopText(await getLang());
  const cart = await readCart();
  if (cartCount(cart) === 0) redirect("/cart");
  const shipping = await fetchStorefrontShipping((await headers()).get("host") ?? "");
  const zones = shipping?.uses_zones ? shipping.zones : [];
  const me = await maybeShopper();
  const saved = me ? await asShopper<ShopperAddress[]>("/storefront/account/addresses") : null;
  const home = saved?.ok ? saved.data[0] : undefined; // the shopper can still change every field

  return (
    <main style={page}>
      <p><Link href="/cart">{t.backToCart}</Link></p>
      <h1>{t.checkout}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={placeOrder} style={card}>
        <label htmlFor="name">{t.name}</label>
        <input id="name" name="name" required maxLength={120} autoComplete="name" defaultValue={me?.name ?? ""} style={field} />
        <label htmlFor="phone">{t.phone}</label>
        <input id="phone" name="phone" required inputMode="tel" autoComplete="tel" placeholder="0712 345 678" defaultValue={me?.phone ?? ""} style={field} />
        <label htmlFor="email">{t.email}</label>
        <input id="email" name="email" type="email" autoComplete="email" defaultValue={me?.email ?? ""} style={field} />

        <fieldset style={{ border: "1px solid #d9d9d9", borderRadius: 6, margin: "0 0 1rem" }}>
          <legend>{t.how}</legend>
          <label><input type="radio" name="method" value="pickup" defaultChecked /> {t.pickup}</label>{" "}
          <label><input type="radio" name="method" value="delivery" /> {t.delivery}{zones.length === 0 ? t.feeSet : ""}</label>
          <p style={{ color: "#555", marginBottom: ".5rem" }}>{t.deliveryNote}</p>
          <label htmlFor="county">{t.county}</label>
          {zones.length > 0 ? (
            <>
              <select id="county" name="county" defaultValue={home?.county ?? ""} style={field}>
                <option value="">{t.chooseCounty}</option>
                {zones.flatMap((z) => z.counties.map((c) => <option key={`${z.name}-${c}`} value={c}>{c}</option>))}
              </select>
              <ul style={{ color: "#555", marginTop: 0 }}>
                {zones.map((z) => (
                  <li key={z.name}>
                    {z.name}: {formatMoney(z.fee_minor, "KES")}{z.free_over_minor ? `, ${t.freeOver} ${formatMoney(z.free_over_minor, "KES")}` : ""} · {z.min_days === z.max_days ? `${z.min_days}` : `${z.min_days}–${z.max_days}`} {t.days}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <input id="county" name="county" maxLength={60} defaultValue={home?.county ?? ""} style={field} />
          )}
          <label htmlFor="town">{t.town}</label>
          <input id="town" name="town" maxLength={60} defaultValue={home?.town ?? ""} style={field} />
          <label htmlFor="address_line">{t.address}</label>
          <input id="address_line" name="address_line" maxLength={200} defaultValue={home?.address_line ?? ""} style={field} />
          <label htmlFor="instructions">{t.instructions}</label>
          <input id="instructions" name="instructions" maxLength={300} defaultValue={home?.instructions ?? ""} style={field} />
        </fieldset>

        <label htmlFor="promo_code">{t.promo}</label>
        <input id="promo_code" name="promo_code" maxLength={40} autoCapitalize="characters" autoComplete="off" style={field} />

        <button type="submit" style={button}>{t.place}</button>
        <p style={{ color: "#555" }}>{t.payNote}</p>
      </form>
    </main>
  );
}
