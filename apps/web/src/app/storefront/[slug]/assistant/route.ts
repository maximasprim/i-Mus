import { NextResponse } from "next/server";
import { storefrontCall } from "@/lib/api";

// Shoppers are anonymous: the Next.js server forwards the question with the shop's host, so the shop is decided by the address, never by the browser.
export async function POST(req: Request) {
  const host = req.headers.get("host") ?? "";
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== host) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  let input: { question?: string };
  try {
    input = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const r = await storefrontCall<Record<string, unknown>>(host, "/storefront/assistant", { method: "POST", body: { question: String(input.question ?? "").slice(0, 300) } });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
