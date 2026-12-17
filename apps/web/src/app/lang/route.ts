import { NextResponse } from "next/server";

// /lang?to=sw&next=/pricing  sets the language cookie and returns to the page the visitor was on.
export async function GET(req: Request) {
  const url = new URL(req.url);
  const to = url.searchParams.get("to") === "sw" ? "sw" : "en";
  const raw = url.searchParams.get("next") ?? "/";
  let next = "/";
  try {
    const u = new URL(raw, url.origin);
    if (u.origin === url.origin && !/[\u0000-\u001f\u007f\\]/.test(raw)) next = u.pathname + u.search;
  } catch {
    // keep "/"
  }
  // A relative Location, so the visitor stays on the host they used (a shop address or the main site) even behind a proxy.
  const res = new NextResponse(null, { status: 303, headers: { Location: next } });
  res.cookies.set("lang", to, { sameSite: "lax", path: "/", maxAge: 60 * 60 * 24 * 365, secure: process.env.NODE_ENV === "production" });
  res.headers.set("Cache-Control", "no-store");
  return res;
}
