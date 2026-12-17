import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";
const OLD = new Set(["sales", "top-products"]);
const TABLES = new Set(["by-category", "margins", "turnover", "suppliers"]);
const DATE = /^\d{4}-\d{2}-\d{2}$/;

// The browser never holds the API token, so the Next.js server fetches the CSV for the signed-in staff member.
export async function GET(req: Request, { params }: { params: Promise<{ tenantId: string; kind: string }> }) {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const { tenantId, kind } = await params;
  if (!OLD.has(kind) && !TABLES.has(kind)) return new NextResponse("Not found", { status: 404 });
  const url = new URL(req.url);
  const qs = new URLSearchParams();
  for (const key of ["from", "to"]) {
    const v = url.searchParams.get(key);
    if (v && DATE.test(v)) qs.set(key, v);
  }
  const res = await fetch(`${API_URL}/api/v1/tenants/${encodeURIComponent(tenantId)}/analytics/${OLD.has(kind) ? `${kind}.csv` : `report-csv/${kind}`}?${qs}`, {
    headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
  });
  if (!res.ok) return new NextResponse("Could not create the report.", { status: res.status === 404 || res.status === 403 ? 404 : 502 });
  return new NextResponse(await res.text(), {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": res.headers.get("content-disposition") ?? `attachment; filename="${kind}.csv"`,
      "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    },
  });
}
