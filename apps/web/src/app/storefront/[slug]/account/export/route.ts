import { NextResponse } from "next/server";
import { host, shopperToken } from "@/lib/shopper";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// The shopper's own data as a JSON file. The sign-in cookie never reaches the browser's scripts, so the server fetches it.
export async function GET() {
  const token = await shopperToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const res = await fetch(`${API_URL}/api/v1/storefront/account/export`, { headers: { Authorization: `Bearer ${token}`, "X-Storefront-Host": await host() }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Could not create the download.", { status: res.status === 401 ? 401 : 502 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: { "Content-Type": "application/json", "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="my-data.json"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" },
  });
}
