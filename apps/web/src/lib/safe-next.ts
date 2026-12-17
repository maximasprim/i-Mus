/** Only same-site back-office paths are allowed as the place to return to; anything else becomes /dashboard. */
export function safeNext(raw: string | null, origin: string): string {
  if (!raw || /[\u0000-\u001f\u007f\\]/.test(raw)) return "/dashboard";
  let u: URL;
  try {
    u = new URL(raw, origin);
  } catch {
    return "/dashboard";
  }
  if (u.origin !== origin) return "/dashboard";
  if (!(u.pathname === "/dashboard" || u.pathname.startsWith("/dashboard/") || u.pathname === "/admin" || u.pathname.startsWith("/admin/"))) return "/dashboard";
  return u.pathname + u.search;
}
