import Link from "next/link";
import { signUp } from "@/app/storefront/account-actions";
import { accountText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, card, errorBox, field, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Register({ searchParams }: { searchParams: Promise<{ error?: string; ref?: string }> }) {
  const { error, ref } = await searchParams;
  const t = accountText(await getLang());
  return (
    <main style={{ ...page, maxWidth: 460 }}>
      <h1>{t.signUp}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={signUp} style={card}>
        {ref ? <input type="hidden" name="referral_code" value={ref.slice(0, 20)} /> : null}
        <label htmlFor="name">{t.name}</label>
        <input id="name" name="name" maxLength={120} autoComplete="name" style={field} />
        <label htmlFor="email">{t.email}</label>
        <input id="email" name="email" type="email" required autoComplete="email" style={field} />
        <label htmlFor="phone">{t.phone}</label>
        <input id="phone" name="phone" inputMode="tel" autoComplete="tel" placeholder="0712 345 678" style={field} />
        <label htmlFor="password">{t.password}</label>
        <input id="password" name="password" type="password" required minLength={10} autoComplete="new-password" aria-describedby="pw-hint" style={field} />
        <p id="pw-hint" style={{ color: "#555", marginTop: 0 }}>{t.passwordHint}</p>
        <button type="submit" style={button}>{t.signUp}</button>
      </form>
      <p>{t.haveAccount} <Link href="/account/login">{t.signIn}</Link></p>
    </main>
  );
}
