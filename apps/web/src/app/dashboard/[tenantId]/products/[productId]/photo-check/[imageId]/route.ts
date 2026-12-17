import { NextResponse } from "next/server";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

// The browser never holds the API token; this route forwards the request from the server.
export async function POST(req: Request, { params }: { params: Promise<{ tenantId: string; productId: string; imageId: string }> }) {
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== req.headers.get("host")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const token = await getToken();
  if (!token) return NextResponse.json({ error: "Your session expired. Please sign in again." }, { status: 401 });
  const { tenantId, productId, imageId } = await params;
  let i: { ai?: boolean; language?: string };
  try {
    i = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const r = await apiCall<Record<string, unknown>>(
    `/tenants/${encodeURIComponent(tenantId)}/products/${encodeURIComponent(productId)}/images/${encodeURIComponent(imageId)}/analyse`,
    { method: "POST", token, body: { ai: i.ai !== false, language: i.language === "sw" ? "sw" : "en" } },
  );
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
