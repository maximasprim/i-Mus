"use client";

import { useState } from "react";

type Setup = { secret: string; otpauth_uri: string; qr_svg?: string | null };
const box: React.CSSProperties = { border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem 1.25rem", marginBottom: "1rem", background: "#fff" };
const input: React.CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", padding: ".6rem .7rem", margin: ".25rem 0 .9rem", border: "1px solid #888", borderRadius: 6, fontSize: "1rem" };

export default function MfaBox({ enabled }: { enabled: boolean }) {
  const [on, setOn] = useState(enabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [setup, setSetup] = useState<Setup | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);

  async function call(step: "setup" | "enable" | "disable", form: HTMLFormElement) {
    const f = new FormData(form);
    setBusy(true); setError("");
    try {
      const res = await fetch("/dashboard/security/mfa", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ step, password: f.get("password") ?? "", code: f.get("code") ?? "" }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setError(typeof data.error === "string" ? data.error : "Something went wrong. Please try again."); return; }
      if (step === "setup") setSetup(data as Setup);
      if (step === "enable") {
        // Turning it on signs this browser out too (all sessions end), so the codes are shown once and the next click goes to sign-in.
        setRecovery((data as { recovery_codes: string[] }).recovery_codes); setSetup(null); setOn(true);
      }
      if (step === "disable") { setOn(false); window.location.href = "/login"; }
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={box}>
      <div aria-live="polite">{error ? <p role="alert" style={{ color: "#8a1c1c" }}>{error}</p> : null}</div>
      {recovery ? (
        <div>
          <p><strong>Save these recovery codes now.</strong> Each works once if you lose your phone. They are not shown again.</p>
          <pre style={{ background: "#f6f6f6", padding: ".75rem", borderRadius: 6 }}>{recovery.join("\n")}</pre>
          <p>Multi-factor sign-in is on. Other devices were signed out, including this one.</p>
          <a href="/login">Sign in again</a>
        </div>
      ) : on ? (
        <form onSubmit={(e) => { e.preventDefault(); void call("disable", e.currentTarget); }}>
          <p>Multi-factor sign-in is <strong>on</strong>. To turn it off, enter your password and a current code or a recovery code.</p>
          <label htmlFor="d-pw">Password</label>
          <input id="d-pw" name="password" type="password" autoComplete="current-password" required style={input} />
          <label htmlFor="d-code">Code</label>
          <input id="d-code" name="code" required maxLength={32} autoComplete="one-time-code" style={input} />
          <button type="submit" disabled={busy}>Turn off</button>
        </form>
      ) : setup ? (
        <form onSubmit={(e) => { e.preventDefault(); void call("enable", e.currentTarget); }}>
          <p>1. In your authenticator app (Google Authenticator, Authy, Microsoft Authenticator…) scan this picture, or add an account with the key below it:</p>
          {setup.qr_svg ? <p><img alt="QR code for your authenticator app" width={200} height={200} src={`data:image/svg+xml;utf8,${encodeURIComponent(setup.qr_svg)}`} style={{ border: "1px solid #ddd" }} /></p> : null}
          <p><code style={{ wordBreak: "break-all" }}>{setup.secret}</code></p>
          <p>Or open <a href={setup.otpauth_uri}>this link</a> on the phone that has the app.</p>
          <p>2. Enter the 6-digit code the app now shows:</p>
          <label htmlFor="e-code">Code</label>
          <input id="e-code" name="code" inputMode="numeric" required maxLength={8} autoComplete="one-time-code" style={input} />
          <button type="submit" disabled={busy}>Turn on</button>
        </form>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void call("setup", e.currentTarget); }}>
          <p>Multi-factor sign-in is <strong>off</strong>. When on, signing in needs your password and a code from an authenticator app.</p>
          <label htmlFor="s-pw">Confirm your password to begin</label>
          <input id="s-pw" name="password" type="password" autoComplete="current-password" required style={input} />
          <button type="submit" disabled={busy}>Set up</button>
        </form>
      )}
    </section>
  );
}
