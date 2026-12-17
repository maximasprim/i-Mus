import Link from "next/link";
import { authed, getRefreshToken } from "@/lib/session";
import { deleteMyAccount, endOtherSessions, endSession, startPhoneCode, verifyPhoneCode } from "@/app/actions";
import { errorBox, okBox, page } from "@/lib/ui";
import MfaBox from "./mfa-box";

export default async function Security({ searchParams }: { searchParams: Promise<{ ok?: string; error?: string; step?: string }> }) {
  const q = await searchParams;
  const me = await authed<{ email: string; mfa_enabled: boolean; phone_verified: boolean; phone: string | null }>("/auth/me");
  if (!me.ok) return <main style={page}><div role="alert" style={errorBox}>{me.message}</div></main>;
  const devices = await authed<{ sessions: { id: string; device: string; ip: string; signed_in_at: string; last_active_at: string; current: boolean }[] }>("/auth/sessions", { method: "POST", body: { refresh_token: (await getRefreshToken()) ?? null } });
  const when = (iso: string) => new Date(iso).toLocaleString("en-KE", { timeZone: "Africa/Nairobi", dateStyle: "medium", timeStyle: "short" });
  return (
    <main style={page}>
      <p><Link href="/dashboard">← Your stores</Link></p>
      <h1>Account security</h1>
      <p>Signed in as {me.data.email}.</p>
      {q.ok ? <div role="status" style={okBox}>{q.ok}</div> : null}
      {q.error ? <div role="alert" style={errorBox}>{q.error}</div> : null}
      <MfaBox enabled={me.data.mfa_enabled} />
      <p style={{ color: "#555" }}>Platform staff must turn this on in production.</p>
      <section aria-label="Signed-in devices">
        <h2>Where you are signed in</h2>
        {devices.ok && devices.data.sessions.length > 0 ? (
          <>
            <ul>
              {devices.data.sessions.map((d) => (
                <li key={d.id} style={{ marginBottom: ".5rem" }}>
                  <strong>{d.device}</strong>{d.current ? " (this device)" : ""} · {d.ip || "address unknown"} · signed in {when(d.signed_in_at)} · last active {when(d.last_active_at)}{" "}
                  {d.current ? null : <form action={endSession} style={{ display: "inline" }}><input type="hidden" name="family_id" value={d.id} /><button type="submit">Sign out</button></form>}
                </li>
              ))}
            </ul>
            {devices.data.sessions.length > 1 ? <form action={endOtherSessions}><button type="submit">Sign out everywhere else</button></form> : null}
            <p style={{ color: "#555" }}>A device you sign out stops being able to renew its session at once; a page it already has open can keep working for up to 30 minutes.</p>
          </>
        ) : <p>No other sign-ins found.</p>}
      </section>
      <section aria-label="Phone number">
        <h2>Phone number</h2>
        <p>{me.data.phone_verified ? `Confirmed: ${me.data.phone}.` : "Not confirmed yet."} We send a six-digit code by text message to a Kenyan mobile number.</p>
        <form action={startPhoneCode}>
          <label htmlFor="phone">{me.data.phone_verified ? "Change number" : "Mobile number"}</label>{" "}
          <input id="phone" name="phone" inputMode="tel" autoComplete="tel" placeholder="0712 345 678" required />{" "}
          <button type="submit">Send code</button>
        </form>
        {q.step === "code" ? (
          <form action={verifyPhoneCode} style={{ marginTop: ".75rem" }}>
            <label htmlFor="code">Code from the text message</label>{" "}
            <input id="code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required />{" "}
            <button type="submit">Confirm</button>
          </form>
        ) : null}
      </section>
      <section aria-label="Your data">
        <h2>Your data</h2>
        <p><a href="/dashboard/security/export">Download the details we hold about your account (.json)</a></p>
        <form action={deleteMyAccount} style={{ marginTop: "1rem" }}>
          <h3>Delete my account</h3>
          <p>This removes your name, email and phone, signs you out everywhere and cannot be undone. If you own a shop you must hand it to another owner first, and platform staff access must be removed first. Records you made in a shop (orders handled, changes logged) stay, without your name.</p>
          <label htmlFor="del-pw">Your password</label>{" "}
          <input id="del-pw" name="password" type="password" autoComplete="current-password" required />{" "}
          <label><input type="checkbox" name="confirm" /> I understand this cannot be undone</label>{" "}
          <button type="submit">Delete my account</button>
        </form>
      </section>
    </main>
  );
}
