import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

// The browser never holds the API token, so the Next.js server fetches the PDF for the signed-in person.
// Only the documents listed here can be fetched, and only with checked parameters.
export async function GET(req: Request, { params }: { params: Promise<{ tenantId: string; kind: string }> }) {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const { tenantId, kind } = await params;
  if (!UUID.test(tenantId)) return new NextResponse("Not found", { status: 404 });
  const q = new URL(req.url).searchParams;
  const range = new URLSearchParams();
  for (const k of ["from", "to"]) {
    const v = q.get(k);
    if (v && DAY.test(v)) range.set(k, v);
  }
  let path: string;
  if (kind === "seller-statements") path = `/vendors/statements.pdf${range.size ? `?${range}` : ""}`;
  else if (kind === "my-statement") path = `/seller/statements.pdf${range.size ? `?${range}` : ""}`;
  else if (kind === "receipt" && UUID.test(q.get("order") ?? "")) path = `/orders/${q.get("order")}/receipt.pdf`;
  else return new NextResponse("Not found", { status: 404 });
  const res = await fetch(`${API_URL}/api/v1/tenants/${tenantId}${path}`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Could not create the file.", { status: res.status === 404 || res.status === 403 ? 404 : 502 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="document.pdf"',
      "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    },
  });
}
