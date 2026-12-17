import { NextResponse } from "next/server";
import { getToken } from "@/lib/session";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

export async function GET() {
  const token = await getToken();
  if (!token) return new NextResponse("Not signed in", { status: 401 });
  const res = await fetch(`${API_URL}/api/v1/auth/me/export`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) return new NextResponse("Could not create the download.", { status: 502 });
  return new NextResponse(await res.arrayBuffer(), {
    headers: { "Content-Type": "application/json", "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="my-account.json"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" },
  });
}
