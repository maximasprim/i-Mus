import { cookies } from "next/headers";

// The cart is a small httpOnly cookie of {product slug: quantity}. It holds no prices: the cart page and the API
// look prices up fresh, so a tampered cookie can change what is requested but never what it costs.
const COOKIE = "cart";
const MAX_LINES = 50;
const MAX_QTY = 1000;
const SLUG = /^[a-z0-9][a-z0-9-]{0,199}$/;

export type Cart = Record<string, number>;
export type Options = Record<string, string>;

// A cart line is keyed by the product slug, plus the shopper's size/colour choice when the product has variants.
export function lineKey(slug: string, options?: Options | null): string {
  const names = options ? Object.keys(options).sort() : [];
  if (names.length === 0) return slug;
  const sorted: Options = {};
  for (const n of names) sorted[n] = options?.[n] ?? "";
  return `${slug}~${encodeURIComponent(JSON.stringify(sorted))}`;
}

export function parseKey(key: string): { slug: string; options: Options | null } {
  const i = key.indexOf("~");
  if (i < 0) return { slug: key, options: null };
  try {
    const parsed: unknown = JSON.parse(decodeURIComponent(key.slice(i + 1)));
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return { slug: "", options: null };
    const entries = Object.entries(parsed);
    if (entries.length === 0 || entries.length > 3 || entries.some(([k, v]) => typeof v !== "string" || k.length > 40 || (v as string).length > 60)) {
      return { slug: "", options: null };
    }
    return { slug: key.slice(0, i), options: Object.fromEntries(entries) as Options };
  } catch {
    return { slug: "", options: null };
  }
}

export async function readCart(): Promise<Cart> {
  const raw = (await cookies()).get(COOKIE)?.value;
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return {};
    const cart: Cart = {};
    for (const [key, qty] of Object.entries(parsed)) {
      if (SLUG.test(parseKey(key).slug) && Number.isInteger(qty) && (qty as number) >= 1 && Object.keys(cart).length < MAX_LINES) {
        cart[key] = Math.min(qty as number, MAX_QTY);
      }
    }
    return cart;
  } catch {
    return {};
  }
}

export async function writeCart(cart: Cart): Promise<void> {
  const jar = await cookies();
  if (Object.keys(cart).length === 0) {
    jar.delete(COOKIE);
    return;
  }
  jar.set(COOKIE, JSON.stringify(cart), { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * 7 });
}

export const cartCount = (cart: Cart): number => Object.values(cart).reduce((a, b) => a + b, 0);
export const isSlug = (s: string): boolean => SLUG.test(s);
export const clampQty = (n: number): number => Math.max(0, Math.min(MAX_QTY, Math.trunc(n)));

// The shopper's proof of ownership of an order. Kept in a cookie rather than the URL so it is not shared by
// copying the link. Someone on another device cannot see the order until accounts for shoppers exist.
export async function saveOrderToken(number: number, token: string): Promise<void> {
  (await cookies()).set(`order-${number}`, token, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * 30 });
}

export async function getOrderToken(number: number): Promise<string | undefined> {
  return (await cookies()).get(`order-${number}`)?.value;
}
