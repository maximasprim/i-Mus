import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { storefrontCall, type ApiResult } from "@/lib/api";

// The shopper's sign-in is an httpOnly cookie. Cookies belong to one host, so a shopper signed in at one shop
// is never sent to another; the API also checks the token was issued for the shop it is talking to.
const COOKIE = "shopper";
const DAYS = 30;

export type ShopperMe = { id: string; email: string; name: string; phone: string | null };
export type ShopperAddress = { id: string; label: string; name: string; phone: string; county: string; town: string; address_line: string; instructions: string };
export type ShopperOrderRow = { number: number; status: string; currency: string; total_minor: number; placed_at: string };
export type ShopperOrder = {
  number: number; status: string; currency: string; subtotal_minor: number; discount_minor: number; tax_minor: number; delivery_fee_minor: number; total_minor: number; placed_at: string;
  delivery: { method?: string; county?: string; town?: string; address_line?: string };
  items: { name: string; quantity: number; unit_price_minor: number; line_total_minor: number }[];
  shipments?: import("@/components/parcels").Parcel[];
};

export const host = async (): Promise<string> => (await headers()).get("host") ?? "";
export const shopperToken = async (): Promise<string | undefined> => (await cookies()).get(COOKIE)?.value || undefined;

export async function setShopperToken(token: string): Promise<void> {
  (await cookies()).set(COOKIE, token, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * DAYS });
}
export async function clearShopperToken(): Promise<void> {
  (await cookies()).delete(COOKIE);
}

/** A call made as the signed-in shopper. A 401 means the sign-in ended, so the cookie is dropped by the caller. */
export async function asShopper<T>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<ApiResult<T>> {
  return storefrontCall<T>(await host(), path, { ...opts, shopperToken: await shopperToken() });
}

/** For account pages: who is signed in, or send them to the sign-in page. */
export async function requireShopper(): Promise<ShopperMe> {
  const r = await asShopper<ShopperMe>("/storefront/account/me");
  if (!r.ok) redirect("/account/login");
  return r.data;
}

/** For pages that only change a little when signed in (the product page, checkout, the header). Never redirects. */
export async function maybeShopper(): Promise<ShopperMe | null> {
  if (!(await shopperToken())) return null;
  const r = await asShopper<ShopperMe>("/storefront/account/me");
  return r.ok ? r.data : null;
}
