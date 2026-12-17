import Link from "next/link";
import { verifyEmail } from "@/app/actions";
import { button, card, errorBox, page } from "@/lib/ui";

// A button (POST) rather than doing the work on page load: mail scanners open links, and that must not use the token up.
export default async function VerifyEmailPage({ searchParams }: { searchParams: Promise<{ token?: string; error?: string }> }) {
  const { token, error } = await searchParams;
  return (
    <main style={{ ...page, maxWidth: 420 }}>
      <h1>Confirm your email</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      {token ? (
        <form action={verifyEmail} style={card}>
          <input type="hidden" name="token" value={token} />
          <p>Press the button to confirm this email address.</p>
          <button type="submit" style={button}>Confirm email</button>
        </form>
      ) : (
        <div role="alert" style={errorBox}>This link is incomplete. Sign in and ask for a new one.</div>
      )}
      <p><Link href="/login">Sign in</Link></p>
    </main>
  );
}
