import Link from "next/link";
import { login } from "@/app/actions";
import { button, card, errorBox, field, okBox, page } from "@/lib/ui";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string; ok?: string; mfa?: string }> }) {
  const { error, ok, mfa } = await searchParams;
  return (
    <main style={{ ...page, maxWidth: 420 }}>
      <h1>Sign in</h1>
      {ok ? <div role="status" style={okBox}>{ok}</div> : null}
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={login} style={card}>
        <label htmlFor="email">Email</label>
        <input id="email" name="email" type="email" autoComplete="email" required style={field} />
        <label htmlFor="password">Password</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required style={field} />
        {mfa ? (
          <>
            <label htmlFor="otp">Authentication code</label>
            <input id="otp" name="otp" inputMode="numeric" autoComplete="one-time-code" autoFocus required maxLength={32} style={field} />
          </>
        ) : null}
        <button type="submit" style={button}>Sign in</button>
      </form>
      <p>
        <Link href="/forgot-password">Forgot your password?</Link>
      </p>
      <p>
        New here? <Link href="/register">Create an account</Link>
      </p>
    </main>
  );
}
