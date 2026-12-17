import Link from "next/link";
import { register } from "@/app/actions";
import { button, card, errorBox, field, page } from "@/lib/ui";

export default async function RegisterPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return (
    <main style={{ ...page, maxWidth: 420 }}>
      <h1>Create your account</h1>
      {error ? <div role="alert" style={errorBox}>{error}</div> : null}
      <form action={register} style={card}>
        <label htmlFor="full_name">Your name</label>
        <input id="full_name" name="full_name" autoComplete="name" required maxLength={120} style={field} />
        <label htmlFor="email">Email</label>
        <input id="email" name="email" type="email" autoComplete="email" required style={field} />
        <label htmlFor="password">Password (at least 10 characters)</label>
        <input id="password" name="password" type="password" autoComplete="new-password" required minLength={10} maxLength={128} style={field} />
        <button type="submit" style={button}>Create account</button>
      </form>
      <p>
        Already registered? <Link href="/login">Sign in</Link>
      </p>
    </main>
  );
}
