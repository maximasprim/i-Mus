import { NextResponse } from "next/server";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

// Forwards multi-factor steps to the API from the server (the browser never holds the API token).
export async function POST(req: Request) {
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== req.headers.get("host")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const token = await getToken();
  if (!token) return NextResponse.json({ error: "Your session expired. Please sign in again." }, { status: 401 });
  let i: { step?: string; password?: string; code?: string };
  try {
    i = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const password = String(i.password ?? "").slice(0, 128);
  const code = String(i.code ?? "").slice(0, 32);
  const [path, body] =
    i.step === "setup" ? ["/auth/mfa/setup", { password }] :
    i.step === "enable" ? ["/auth/mfa/enable", { code }] :
    i.step === "disable" ? ["/auth/mfa/disable", { password, code }] : [null, null];
  if (!path) return NextResponse.json({ error: "Bad request." }, { status: 400 });
  const r = await apiCall<Record<string, unknown>>(path, { method: "POST", token, body });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
