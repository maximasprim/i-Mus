import Link from "next/link";
import { resetPassword } from "@/app/actions";
import { button, card, errorBox, field, page } from "@/lib/ui";

export default async function ResetPasswordPage({ searchParams }: { searchParams: Promise<{ token?: string; error?: string }> }) {
  const { token, error } = await searchParams;
  if (!token) {
    return (
      <main style={{ ...page, maxWidth: 420 }}>
        <h1>Choose a new password</h1>
        <div role="alert" style={errorBox}>This link is incomplete. Ask for a new one.</div>
        <p><Link href="/forgot-password">Send a new link</Link></p>
      </main>
    );
  }
  return (
    <main style={{ ...page, maxWidth: 420 }}>
      <h1>Choose a new password</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={resetPassword} style={card}>
        <input type="hidden" name="token" value={token} />
        <label htmlFor="password">New password (at least 10 characters)</label>
        <input id="password" name="password" type="password" autoComplete="new-password" minLength={10} required style={field} />
        <label htmlFor="confirm">Repeat the new password</label>
        <input id="confirm" name="confirm" type="password" autoComplete="new-password" minLength={10} required style={field} />
        <button type="submit" style={button}>Change password</button>
      </form>
    </main>
  );
}
