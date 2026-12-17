import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// The browser never holds the API token, so the Next.js server fetches the CSV for the signed-in staff member.
export async function GET(_req: Request, { params }: { params: Promise<{ tenantId: string }> }) {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const { tenantId } = await params;
  const res = await fetch(`${API_URL}/api/v1/tenants/${encodeURIComponent(tenantId)}/products/export.csv`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Could not create the file.", { status: res.status === 404 || res.status === 403 ? 404 : 502 });
  return new NextResponse(await res.text(), {
    headers: { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="products.csv"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" },
  });
}
