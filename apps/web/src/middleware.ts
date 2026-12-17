import { NextResponse, type NextRequest } from "next/server";

/**
 * Host-based tenant routing.
 *   <slug>.<PLATFORM_DOMAIN>  -> /storefront/<slug>/...   (rewrite, URL unchanged)
 *   verified custom domain    -> /storefront/_host/...     (page asks the API to resolve the host)
 *   platform apex / www       -> marketing site and back-office as normal
 *
 * This only chooses which public page to render. Authority over tenant data is enforced by the API,
 * which re-verifies membership for every back-office call.
 */
const PLATFORM_DOMAIN = (process.env.NEXT_PUBLIC_PLATFORM_DOMAIN ?? "localhost").toLowerCase();
const RESERVED = new Set(["www", "api", "admin", "app"]);

export function middleware(req: NextRequest) {
  const host = (req.headers.get("host") ?? "").split(":")[0]!.toLowerCase();
  const { pathname } = req.nextUrl;
  // Pages can read where the visitor is (for the language switch's "come back here" link).
  const forward = new Headers(req.headers);
  forward.set("x-pathname", pathname + req.nextUrl.search);
  const next = () => NextResponse.next({ request: { headers: forward } });

  // Back-office pages: when the 30-minute session cookie is gone but a refresh cookie remains, renew quietly first.
  // Only for ordinary page loads: form submissions cannot be redirected to a GET-only route, and prefetches must not spend the refresh token.
  const plainLoad = req.method === "GET" && !req.headers.get("next-router-prefetch") && req.headers.get("purpose") !== "prefetch";
  if (plainLoad && (pathname.startsWith("/dashboard") || pathname.startsWith("/admin")) && !req.cookies.get("session") && req.cookies.get("refresh")) {
    const renew = req.nextUrl.clone();
    renew.pathname = "/session/renew";
    renew.search = `?next=${encodeURIComponent(pathname + req.nextUrl.search)}`;
    return NextResponse.redirect(renew);
  }

  // Never rewrite internal, API or back-office paths.
  if (pathname.startsWith("/_next") || pathname.startsWith("/api") || pathname.startsWith("/dashboard") || pathname.startsWith("/session") || pathname === "/lang" || pathname === "/sw.js" || pathname === "/offline.html" || pathname.startsWith("/icons/")) {
    return next();
  }

  const url = req.nextUrl.clone();
  const suffix = `.${PLATFORM_DOMAIN}`;

  if (host === PLATFORM_DOMAIN || host === `www.${PLATFORM_DOMAIN}`) {
    return next();
  }
  if (host.endsWith(suffix)) {
    const slug = host.slice(0, -suffix.length);
    if (slug && !slug.includes(".") && !RESERVED.has(slug)) {
      url.pathname = `/storefront/${slug}${pathname === "/" ? "" : pathname}`;
      return NextResponse.rewrite(url, { request: { headers: forward } });
    }
    return next();
  }
  // Anything else is treated as a candidate custom domain.
  url.pathname = `/storefront/_host${pathname === "/" ? "" : pathname}`;
  return NextResponse.rewrite(url, { request: { headers: forward } });
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
