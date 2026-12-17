import { NextResponse } from "next/server";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// Public photo of a published product. The store comes from the Host header, exactly as for every storefront page,
// so a photo can only be fetched through the store that owns it.
export async function GET(req: Request, { params }: { params: Promise<{ imageId: string }> }) {
  const { imageId } = await params;
  const res = await fetch(`${API_URL}/api/v1/storefront/media/${encodeURIComponent(imageId)}`, {
    headers: { "X-Storefront-Host": req.headers.get("host") ?? "" },
  });
  if (!res.ok) return new NextResponse("Not found", { status: 404 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: { "Content-Type": res.headers.get("content-type") ?? "application/octet-stream", "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=300" },
  });
}
