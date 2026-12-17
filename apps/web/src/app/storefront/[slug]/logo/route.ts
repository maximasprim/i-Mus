import { NextResponse } from "next/server";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// The shop's logo. The store comes from the Host header, like every storefront page.
export async function GET(req: Request) {
  const res = await fetch(`${API_URL}/api/v1/storefront/logo`, { headers: { "X-Storefront-Host": req.headers.get("host") ?? "" } });
  if (!res.ok) return new NextResponse("Not found", { status: 404 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: { "Content-Type": res.headers.get("content-type") ?? "application/octet-stream", "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=300" },
  });
}
