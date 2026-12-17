import { NextResponse } from "next/server";
import { apiCall } from "@/lib/api";
import { getToken } from "@/lib/session";

// Forwards a pasted or chosen CSV to the API from the server (the browser never holds the API token).
export async function POST(req: Request, { params }: { params: Promise<{ tenantId: string }> }) {
  const origin = req.headers.get("origin");
  if (origin && new URL(origin).host !== req.headers.get("host")) return NextResponse.json({ error: "Not allowed." }, { status: 403 });
  const token = await getToken();
  if (!token) return NextResponse.json({ error: "Your session expired. Please sign in again." }, { status: 401 });
  const { tenantId } = await params;
  let input: { mode?: string; csv?: string; skip_invalid?: boolean };
  try {
    input = await req.json();
  } catch {
    return NextResponse.json({ error: "Bad request." }, { status: 400 });
  }
  const path = input.mode === "background" ? "products/import/background" : input.mode === "import" ? "products/import" : "products/import/preview";
  const cap = input.mode === "background" ? 5_000_000 : 1_000_000;
  const r = await apiCall<Record<string, unknown>>(`/tenants/${encodeURIComponent(tenantId)}/${path}`, {
    method: "POST", token, body: { csv: String(input.csv ?? "").slice(0, cap), skip_invalid: input.skip_invalid === true },
  });
  if (!r.ok) return NextResponse.json({ error: r.message }, { status: r.status });
  return NextResponse.json(r.data, { headers: { "Cache-Control": "no-store" } });
}
