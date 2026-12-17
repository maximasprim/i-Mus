import Link from "next/link";
import { signIn } from "@/app/storefront/account-actions";
import { accountText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, card, errorBox, field, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Login({ searchParams }: { searchParams: Promise<{ error?: string; next?: string }> }) {
  const { error, next } = await searchParams;
  const t = accountText(await getLang());
  return (
    <main style={{ ...page, maxWidth: 460 }}>
      <h1>{t.signIn}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={signIn} style={card}>
        <input type="hidden" name="next" value={next ?? ""} />
        <label htmlFor="email">{t.email}</label>
        <input id="email" name="email" type="email" required autoComplete="email" style={field} />
        <label htmlFor="password">{t.password}</label>
        <input id="password" name="password" type="password" required autoComplete="current-password" style={field} />
        <button type="submit" style={button}>{t.signIn}</button>
      </form>
      <p><Link href="/account/forgot">{t.forgot}</Link></p>
      <p>{t.noAccount} <Link href="/account/register">{t.signUp}</Link></p>
    </main>
  );
}
