import { resetPassword } from "@/app/storefront/account-actions";
import { accountText } from "@/lib/shop-text";
import { getLang } from "@/lib/lang";
import { button, card, errorBox, field, page } from "@/lib/ui";

export const dynamic = "force-dynamic";

export default async function Reset({ searchParams }: { searchParams: Promise<{ error?: string; token?: string }> }) {
  const { error, token } = await searchParams;
  const t = accountText(await getLang());
  return (
    <main style={{ ...page, maxWidth: 460 }}>
      <h1>{t.resetTitle}</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={resetPassword} style={card}>
        <input type="hidden" name="token" value={token ?? ""} />
        <label htmlFor="password">{t.newPassword}</label>
        <input id="password" name="password" type="password" required minLength={10} autoComplete="new-password" aria-describedby="pw-hint" style={field} />
        <p id="pw-hint" style={{ color: "#555", marginTop: 0 }}>{t.passwordHint}</p>
        <button type="submit" style={button}>{t.save}</button>
      </form>
    </main>
  );
}
