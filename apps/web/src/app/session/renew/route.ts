import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { apiCall } from "@/lib/api";
import { safeNext } from "@/lib/safe-next";

// Signs the person back in quietly when the 30-minute session cookie ran out but the refresh cookie is still good.
// Cookies cannot be changed while a page renders, so the middleware sends the browser here first, then back to where it was going.

// Relative Location, so the person stays on the host they used even when this server sits behind a proxy and sees an internal address.
const go = (path: string) => new NextResponse(null, { status: 303, headers: { Location: path } });

export async function GET(req: Request) {
  const url = new URL(req.url);
  const next = safeNext(url.searchParams.get("next"), url.origin);
  const attempt = Number(url.searchParams.get("n") ?? "0") || 0;
  const login = (clear: boolean) => {
    const res = go("/login?error=" + encodeURIComponent("Your session expired. Please sign in again."));
    if (clear) {
      res.cookies.delete("session");
      res.cookies.delete("refresh");
    }
    return res;
  };
  const refresh = (await cookies()).get("refresh")?.value;
  if (!refresh) return login(true);
  const r = await apiCall<{ access_token: string; refresh_token: string }>("/auth/refresh", { method: "POST", body: { refresh_token: refresh } });
  if (!r.ok) {
    // 409 means another request (a second tab, a prefetch) just renewed with this same token. Its new cookies are on their
    // way to the browser, so try again a couple of times instead of signing the person out.
    if (r.status === 409 && attempt < 3) {
      return go(`/session/renew?next=${encodeURIComponent(next)}&n=${attempt + 1}`);
    }
    return login(r.status !== 409);
  }
  const secure = process.env.NODE_ENV === "production";
  const res = go(next);
  res.cookies.set("session", r.data.access_token, { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: 60 * 30 });
  res.cookies.set("refresh", r.data.refresh_token, { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: 60 * 60 * 24 * 14 });
  res.headers.set("Cache-Control", "no-store");
  return res;
}
