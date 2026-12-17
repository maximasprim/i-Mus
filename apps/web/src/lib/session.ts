import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { apiCall, type ApiResult } from "@/lib/api";

const COOKIE = "session";
const REFRESH = "refresh";
const MAX_AGE_SECONDS = 60 * 30; // matches the API's 30-minute access token
const REFRESH_MAX_AGE_SECONDS = 60 * 60 * 24 * 14; // matches the API's idle limit for a refresh token

export async function getToken(): Promise<string | undefined> {
  return (await cookies()).get(COOKIE)?.value;
}

export async function getRefreshToken(): Promise<string | undefined> {
  return (await cookies()).get(REFRESH)?.value;
}

export async function setToken(token: string, refresh?: string): Promise<void> {
  if (refresh) {
    (await cookies()).set(REFRESH, refresh, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: REFRESH_MAX_AGE_SECONDS });
  }
  (await cookies()).set(COOKIE, token, {
    httpOnly: true, // not readable from browser JavaScript
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: MAX_AGE_SECONDS,
  });
}

export async function clearToken(): Promise<void> {
  (await cookies()).delete(COOKIE);
  (await cookies()).delete(REFRESH);
}

export async function requireToken(): Promise<string> {
  const token = await getToken();
  if (!token) redirect("/login");
  return token;
}

/** Calls the API as the signed-in user; an expired or invalid token sends them back to sign in. */
export async function authed<T>(path: string, opts: { method?: string; body?: unknown; raw?: { data: ArrayBuffer; contentType: string } } = {}): Promise<ApiResult<T>> {
  const token = await requireToken();
  const result = await apiCall<T>(path, { ...opts, token });
  if (!result.ok && result.status === 401) redirect("/login?error=" + encodeURIComponent("Your session expired. Please sign in again."));
  return result;
}
