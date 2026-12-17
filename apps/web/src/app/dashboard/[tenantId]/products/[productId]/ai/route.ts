import { NextResponse } from "next/server";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

// The browser never holds the API token, so the panel talks to this route and the Next.js server calls the API.
export async function POST(req: Request, { params }: { params: Promise<{ tenantId: string; productId: string }> }) {
  // Cookies are SameSite=Lax already; also insist the request comes from this site's own pages.
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== req.headers.get("host")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const token = await getToken();
  if (!token) return NextResponse.json({ error: "Your session expired. Please sign in again." }, { status: 401 });
  const { tenantId, productId } = await params;
  let input: { notes?: string; tone?: string; language?: string; improve?: boolean };
  try {
    input = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const r = await apiCall<{ suggestion: Record<string, unknown>; notice: string }>(`/tenants/${encodeURIComponent(tenantId)}/ai/listing`, {
    method: "POST", token,
    body: {
      product_id: productId, notes: String(input.notes ?? "").slice(0, 1000), tone: input.tone ?? "friendly", language: input.language ?? "en", improve: input.improve === true,
    },
  });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
