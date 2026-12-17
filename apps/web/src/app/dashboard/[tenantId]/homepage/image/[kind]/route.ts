import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// Staff preview of an image slot. The browser never holds the API token, so the Next.js server fetches it.
export async function GET(_req: Request, { params }: { params: Promise<{ tenantId: string; kind: string }> }) {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const { tenantId, kind } = await params;
  const res = await fetch(`${API_URL}/api/v1/tenants/${encodeURIComponent(tenantId)}/storefront/images/${encodeURIComponent(kind)}`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Not found", { status: 404 });
  return new NextResponse(await res.arrayBuffer(), { headers: { "Content-Type": res.headers.get("content-type") ?? "application/octet-stream", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store" } });
}
