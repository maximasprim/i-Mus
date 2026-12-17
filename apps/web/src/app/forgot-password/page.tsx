import Link from "next/link";
import { forgotPassword } from "@/app/actions";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export default async function ForgotPasswordPage({ searchParams }: { searchParams: Promise<{ error?: string; ok?: string }> }) {
  const { error, ok } = await searchParams;
  return (
    <main style={{ ...page, maxWidth: 420 }}>
      <h1>Reset your password</h1>
      {ok ? <div role="status" style={okBox}>{ok}</div> : null}
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={forgotPassword} style={card}>
        <label htmlFor="email">Email</label>
        <input id="email" name="email" type="email" autoComplete="email" required style={field} />
        <button type="submit" style={button}>Send reset link</button>
      </form>
      <p>
        <Link href="/login">Back to sign in</Link>
      </p>
    </main>
  );
}
