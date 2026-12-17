import Link from "next/link";
import { addAddress, changePassword, deleteAccount, removeAddress, saveProfile, signOut, signOutEverywhere } from "@/app/storefront/account-actions";
import { formatMoney } from "@/lib/api";
import { asShopper, requireShopper, type ShopperAddress, type ShopperOrderRow } from "@/lib/shopper";
import { accountText, orderStatus } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, buttonQuiet, card, errorBox, field, okBox, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Account({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const { error, saved } = await searchParams;
  const lang = await getLang();
  const t = accountText(lang);
  const status = orderStatus(lang);
  const me = await requireShopper();
  const [addr, orders] = await Promise.all([asShopper<ShopperAddress[]>("/storefront/account/addresses"), asShopper<ShopperOrderRow[]>("/storefront/account/orders")]);
  const addresses = addr.ok ? addr.data : [];
  const rows = orders.ok ? orders.data : [];

  return (
    <main style={page}>
      <h1>{t.account}</h1>
      <p style={{ color: "#555" }}>{me.email}</p>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {saved ? <div role="status" style={okBox}>{t.saved}</div> : null}
      <p><Link href="/account/wishlist">{t.wishlist}</Link> · <Link href="/account/rewards">{lang === "sw" ? "Zawadi" : "Rewards"}</Link></p>

      <section aria-labelledby="orders-h" style={card}>
        <h2 id="orders-h">{t.myOrders}</h2>
        {rows.length === 0 ? <p>{t.noOrders}</p> : (
          <ul>{rows.map((o) => (
            <li key={o.number}><Link href={`/account/orders/${o.number}`}>{t.order(o.number)}</Link> · {status[o.status] ?? o.status} · {formatMoney(o.total_minor, o.currency)}</li>
          ))}</ul>
        )}
      </section>

      <section aria-labelledby="profile-h">
        <form action={saveProfile} style={card}>
          <h2 id="profile-h">{t.profile}</h2>
          <label htmlFor="name">{t.name}</label>
          <input id="name" name="name" defaultValue={me.name} maxLength={120} autoComplete="name" style={field} />
          <label htmlFor="phone">{t.phone}</label>
          <input id="phone" name="phone" defaultValue={me.phone ?? ""} inputMode="tel" autoComplete="tel" style={field} />
          <button type="submit" style={button}>{t.save}</button>
        </form>
      </section>

      <section aria-labelledby="addr-h" style={card}>
        <h2 id="addr-h">{t.addresses}</h2>
        {addresses.length === 0 ? <p>{t.noAddresses}</p> : (
          <ul style={{ listStyle: "none", padding: 0 }}>
            {addresses.map((a) => (
              <li key={a.id} style={{ marginBottom: ".75rem" }}>
                <strong>{a.label || a.name}</strong><br />
                {a.name}, {a.phone}<br />
                {a.address_line}{a.town ? `, ${a.town}` : ""}, {a.county}
                <form action={removeAddress} style={{ display: "inline", marginLeft: ".75rem" }}>
                  <input type="hidden" name="id" value={a.id} />
                  <button type="submit" style={{ ...buttonQuiet, padding: ".2rem .6rem" }} aria-label={`${t.remove} ${a.label || a.name}`}>{t.remove}</button>
                </form>
              </li>
            ))}
          </ul>
        )}
        <form action={addAddress}>
          <h3>{t.addAddress}</h3>
          <label htmlFor="a-label">{t.label}</label>
          <input id="a-label" name="label" maxLength={40} style={field} />
          <label htmlFor="a-name">{t.name}</label>
          <input id="a-name" name="name" required maxLength={120} defaultValue={me.name} style={field} />
          <label htmlFor="a-phone">{t.phone.replace(" (optional)", "").replace(" (si lazima)", "")}</label>
          <input id="a-phone" name="phone" required inputMode="tel" defaultValue={me.phone ?? ""} style={field} />
          <label htmlFor="a-county">{t.county}</label>
          <input id="a-county" name="county" required maxLength={60} style={field} />
          <label htmlFor="a-town">{t.town}</label>
          <input id="a-town" name="town" maxLength={60} style={field} />
          <label htmlFor="a-line">{t.street}</label>
          <input id="a-line" name="address_line" required maxLength={200} style={field} />
          <label htmlFor="a-ins">{t.instructions}</label>
          <input id="a-ins" name="instructions" maxLength={300} style={field} />
          <button type="submit" style={button}>{t.save}</button>
        </form>
      </section>

      <section aria-labelledby="pw-h">
        <form action={changePassword} style={card}>
          <h2 id="pw-h">{t.changePassword}</h2>
          <label htmlFor="cur">{t.currentPassword}</label>
          <input id="cur" name="current_password" type="password" required autoComplete="current-password" style={field} />
          <label htmlFor="new">{t.newPassword}</label>
          <input id="new" name="new_password" type="password" required minLength={10} autoComplete="new-password" style={field} />
          <button type="submit" style={button}>{t.save}</button>
        </form>
      </section>

      <div style={{ display: "flex", gap: ".75rem", flexWrap: "wrap", marginBottom: "1.5rem" }}>
        <form action={signOut}><button type="submit" style={buttonQuiet}>{t.signOut}</button></form>
        <form action={signOutEverywhere}><button type="submit" style={buttonQuiet}>{t.signOutEverywhere}</button></form>
      </div>

      <p><a href="/account/export">{lang === "sw" ? "Pakua data yangu (.json)" : "Download my data (.json)"}</a></p>

      <section aria-labelledby="del-h">
        <form action={deleteAccount} style={card}>
          <h2 id="del-h">{t.deleteTitle}</h2>
          <p>{t.deleteBody}</p>
          <label htmlFor="del-pw">{t.password}</label>
          <input id="del-pw" name="password" type="password" required autoComplete="current-password" style={field} />
          <button type="submit" style={{ ...button, background: "#b91c1c" }}>{t.deleteButton}</button>
        </form>
      </section>
    </main>
  );
}
