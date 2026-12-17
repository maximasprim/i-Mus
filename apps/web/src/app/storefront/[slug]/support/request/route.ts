import { NextResponse } from "next/server";
import { storefrontCall } from "@/lib/api";

export async function POST(req: Request) {
  const host = req.headers.get("host") ?? "";
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== host) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  let i: { name?: string; contact?: string; message?: string; reason?: string };
  try {
    i = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const r = await storefrontCall<Record<string, unknown>>(host, "/storefront/support/request", {
    method: "POST", body: { name: String(i.name ?? "").slice(0, 200), contact: String(i.contact ?? "").slice(0, 300), message: String(i.message ?? "").slice(0, 3000), reason: i.reason ? String(i.reason).slice(0, 60) : null },
  });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
