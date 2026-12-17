import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// "shop" = the whole shop as a zip of spreadsheets (owner only); "customer" = what the shop holds about one customer (?id=).
export async function GET(req: Request, { params }: { params: Promise<{ tenantId: string; what: string }> }) {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const { tenantId, what } = await params;
  if (!UUID.test(tenantId)) return new NextResponse("Not found", { status: 404 });
  let path: string;
  if (what === "shop") path = `/tenants/${tenantId}/export.zip`;
  else if (what === "customer") {
    const id = new URL(req.url).searchParams.get("id") ?? "";
    if (!UUID.test(id)) return new NextResponse("Not found", { status: 404 });
    path = `/tenants/${tenantId}/customers/${id}/export`;
  } else return new NextResponse("Not found", { status: 404 });
  const res = await fetch(`${API_URL}/api/v1${path}`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Could not create the download.", { status: res.status === 404 || res.status === 403 ? 404 : 502 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("content-disposition") ?? `attachment; filename="${what}-export"`,
      "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    },
  });
}
