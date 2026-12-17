import { NextResponse } from "next/server";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

// The browser never holds the API token; this route forwards the request from the server.
export async function POST(req: Request, { params }: { params: Promise<{ tenantId: string }> }) {
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== req.headers.get("host")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const token = await getToken();
  if (!token) return NextResponse.json({ error: "Your session expired. Please sign in again." }, { status: 401 });
  const { tenantId } = await params;
  let i: { kind?: string; product_ids?: string[]; goal?: string; offer?: string; tone?: string; language?: string };
  try {
    i = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const r = await apiCall<Record<string, unknown>>(`/tenants/${encodeURIComponent(tenantId)}/ai/marketing`, {
    method: "POST", token,
    body: {
      kind: i.kind, product_ids: Array.isArray(i.product_ids) ? i.product_ids.slice(0, 5) : [], goal: String(i.goal ?? "").slice(0, 300),
      offer: String(i.offer ?? "").slice(0, 200), tone: i.tone ?? "friendly", language: i.language ?? "en",
    },
  });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
