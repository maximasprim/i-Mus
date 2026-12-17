import Link from "next/link";
import { forgotPassword } from "@/app/storefront/account-actions";
import { accountText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Forgot({ searchParams }: { searchParams: Promise<{ error?: string; sent?: string }> }) {
  const { error, sent } = await searchParams;
  const t = accountText(await getLang());
  return (
    <main style={{ ...page, maxWidth: 460 }}>
      <h1>{t.forgotTitle}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {sent ? <div role="status" style={okBox}>{t.sent}</div> : null}
      <p>{t.forgotBody}</p>
      <form action={forgotPassword} style={card}>
        <label htmlFor="email">{t.email}</label>
        <input id="email" name="email" type="email" required autoComplete="email" style={field} />
        <button type="submit" style={button}>{t.sendLink}</button>
      </form>
      <p><Link href="/account/login">{t.signIn}</Link></p>
    </main>
  );
}
