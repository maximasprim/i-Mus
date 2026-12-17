import { NextResponse } from "next/server";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// Favicon, sharing image and homepage banner picture. The store comes from the Host header, like every storefront page.
export async function GET(req: Request, { params }: { params: Promise<{ kind: string }> }) {
  const { kind } = await params;
  const res = await fetch(`${API_URL}/api/v1/storefront/images/${encodeURIComponent(kind)}`, { headers: { "X-Storefront-Host": req.headers.get("host") ?? "" } });
  if (!res.ok) return new NextResponse("Not found", { status: 404 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: { "Content-Type": res.headers.get("content-type") ?? "application/octet-stream", "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=300" },
  });
}
