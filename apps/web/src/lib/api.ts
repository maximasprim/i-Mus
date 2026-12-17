// Server-side API access. API_URL is a server-only env var (never NEXT_PUBLIC_).
const API_URL = process.env.API_URL ?? "http://localhost:8000";

export type Product = {
  id: string;
  name: string;
  slug: string;
  description: string;
  price_minor: number;
  currency: string;
  attributes: Record<string, string | number | boolean | null>;
  images: { id: string; alt_text: string; position: number }[];
  variants?: Variant[];
  option_matrix?: Record<string, string[]>;
  seo_title?: string | null;
  seo_description?: string | null;
  tags?: string[];
  keywords?: string[];
  vendor_name?: string | null;
  compare_at_price_minor?: number | null;
  discount_percent?: number | null;
  barcode?: string | null;
  brand?: string | null;
  manufacturer?: string | null;
  weight_grams?: number | null;
  length_mm?: number | null;
  width_mm?: number | null;
  height_mm?: number | null;
};

export type Variant = { id: string; options: Record<string, string>; label: string; sku: string | null; price_minor: number; available: number | null };

export type ProductPage = { items: Product[]; total: number; limit: number; offset: number; did_you_mean?: string | null; sort?: string | null };

export type SearchParams = { q?: string; category?: string; min_price?: string; max_price?: string; in_stock?: boolean; min_rating?: string; sort?: string; attr?: string[]; limit?: number; offset?: number };
export type ShopCategory = { id: string; name: string; slug: string; parent_id: string | null; count: number };
export type ShopFilters = { price: { min: number; max: number } | null; attributes: { code: string; label: string; values: { value: string; count: number }[] }[] };

function searchQuery(p: SearchParams): string {
  const qs = new URLSearchParams();
  if (p.q) qs.set("q", p.q);
  if (p.category) qs.set("category", p.category);
  if (p.min_price) qs.set("min_price", p.min_price);
  if (p.max_price) qs.set("max_price", p.max_price);
  if (p.in_stock) qs.set("in_stock", "true");
  if (p.min_rating) qs.set("min_rating", p.min_rating);
  if (p.sort) qs.set("sort", p.sort);
  for (const a of p.attr ?? []) qs.append("attr", a);
  if (p.limit) qs.set("limit", String(p.limit));
  if (p.offset) qs.set("offset", String(p.offset));
  const text = qs.toString();
  return text ? `?${text}` : "";
}

/** Search the shop. A 422 (bad price or filter typed into the address bar) comes back as a message instead of throwing. */
export async function searchStorefront(storefrontHost: string, p: SearchParams): Promise<{ ok: true; page: ProductPage } | { ok: false; message: string }> {
  const r = await apiCall<ProductPage>(`/storefront/products${searchQuery(p)}`, { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? { ok: true, page: r.data } : { ok: false, message: r.message };
}

export async function fetchShopRatings(storefrontHost: string, slugs: string[]): Promise<Record<string, { count: number; average: number }>> {
  if (slugs.length === 0) return {};
  const r = await apiCall<Record<string, { count: number; average: number }>>(`/storefront/ratings?slugs=${encodeURIComponent(slugs.slice(0, 50).join(","))}`, { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : {};
}

export async function fetchShopCategories(storefrontHost: string): Promise<ShopCategory[]> {
  const r = await apiCall<ShopCategory[]>("/storefront/categories", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : [];
}

export async function fetchShopFilters(storefrontHost: string, category?: string): Promise<ShopFilters> {
  const r = await apiCall<ShopFilters>(`/storefront/filters${category ? `?category=${encodeURIComponent(category)}` : ""}`, { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : { price: null, attributes: [] };
}

export async function fetchStorefrontProducts(storefrontHost: string, slugs?: string[]): Promise<ProductPage | null> {
  const qs = slugs && slugs.length > 0 ? `?slugs=${encodeURIComponent(slugs.slice(0, 12).join(","))}` : "";
  const res = await fetch(`${API_URL}/api/v1/storefront/products${qs}`, {
    headers: { "X-Storefront-Host": storefrontHost },
    cache: "no-store", // tenant data must never land in a shared cache
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Storefront request failed (${res.status})`);
  return (await res.json()) as ProductPage;
}

export const IMAGE_MAX_BYTES = 3 * 1024 * 1024;

export function formatMoney(minor: number, currency: string): string {
  return new Intl.NumberFormat("en-KE", { style: "currency", currency }).format(minor / 100);
}

// ---------- authenticated back-office calls (server-side only) ----------

export type ApiResult<T> = { ok: true; data: T } | { ok: false; status: number; message: string };

function describeError(body: unknown): string {
  const detail = (body as { error?: { detail?: unknown } } | null)?.error?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const item = d as { field?: string; message?: string };
        return item.field ? `${item.field}: ${item.message ?? "invalid"}` : String(item.message ?? d);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") {
    const d = detail as { message?: string; errors?: string[]; missing?: string[]; code?: string };
    if (d.message) return d.message;
    if (d.errors) return d.errors.join("; ");
    if (d.missing) return `Not ready yet. Still needed: ${d.missing.join(", ")}`;
    if (d.code) return d.code;
  }
  return "Something went wrong. Please try again.";
}

export async function apiCall<T>(
  path: string,
  opts: { method?: string; body?: unknown; raw?: { data: ArrayBuffer; contentType: string }; token?: string; headers?: Record<string, string> } = {},
): Promise<ApiResult<T>> {
  let res: Response;
  // The API sees this server as its caller. Pass on the visitor's address (as set by the platform's proxy) so per-visitor
  // rate limits tell shoppers apart; the API trusts it only when TRUSTED_PROXY_HOPS is set.
  const forwarded: Record<string, string> = {};
  try {
    const { headers } = await import("next/headers");
    const h = await headers();
    const xff = h.get("x-forwarded-for");
    if (xff) forwarded["X-Forwarded-For"] = xff;
    const ua = h.get("user-agent"); // only so the "signed-in devices" list can say "Chrome on Android"; the API never decides anything from it
    if (ua) forwarded["X-Client-User-Agent"] = ua.slice(0, 300);
  } catch {
    // not inside a request (build time or tests): nothing to forward
  }
  try {
    res = await fetch(`${API_URL}/api/v1${path}`, {
      method: opts.method ?? "GET",
      headers: {
        ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(opts.raw ? { "Content-Type": opts.raw.contentType } : {}),
        ...(opts.token ? { Authorization: `Bearer ${opts.token}` } : {}),
        ...forwarded,
        ...(opts.headers ?? {}),
      },
      body: opts.raw ? opts.raw.data : opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: "no-store",
    });
  } catch {
    return { ok: false, status: 0, message: "Cannot reach the server. Please try again shortly." };
  }
  if (res.status === 204) return { ok: true, data: undefined as T };
  const json: unknown = await res.json().catch(() => null);
  if (!res.ok) return { ok: false, status: res.status, message: describeError(json) };
  return { ok: true, data: json as T };
}

// ---------- public storefront: cart, checkout, order tracking ----------

export type ShippingInfo = {
  uses_zones: boolean;
  flat_fee_minor: number;
  zones: { name: string; counties: string[]; fee_minor: number; free_over_minor: number | null; min_days: number; max_days: number }[];
};

export async function fetchStorefrontShipping(storefrontHost: string): Promise<ShippingInfo | null> {
  const r = await apiCall<ShippingInfo>("/storefront/shipping", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : null;
}

export async function fetchStorefrontProduct(storefrontHost: string, slug: string): Promise<Product | null> {
  const r = await apiCall<Product>(`/storefront/products/${encodeURIComponent(slug)}`, { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : null;
}

export type Theme = { preset: "classic" | "modern" | "earthy"; accent: string; title: string; tagline: string; announcement: string; footer: string; grid_columns: number; has_logo?: boolean };
export const DEFAULT_THEME: Theme = { preset: "classic", accent: "#14532d", title: "Shop", tagline: "", announcement: "", footer: "", grid_columns: 3 };

export type Link = { label: string; href: string };
export type HomeSection =
  | { type: "featured_products"; title: string; product_slugs: string[] }
  | { type: "all_products"; title: string }
  | { type: "banner"; text: string; label: string; href: string }
  | { type: "text"; heading: string; body: string };
export type Layout = {
  hero: { headline: string; subline: string; button_label: string; button_href: string } | null;
  sections: HomeSection[]; nav: Link[]; footer_links: Link[]; seo_title: string; seo_description: string; images: string[];
};
export const DEFAULT_LAYOUT: Layout = { hero: null, sections: [{ type: "all_products", title: "" }], nav: [], footer_links: [], seo_title: "", seo_description: "", images: [] };

export async function fetchStorefrontLayout(storefrontHost: string): Promise<Layout> {
  const r = await apiCall<Layout>("/storefront/layout", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : DEFAULT_LAYOUT;
}

export async function fetchStorefrontTheme(storefrontHost: string): Promise<Theme> {
  const r = await apiCall<Theme>("/storefront/theme", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok ? r.data : DEFAULT_THEME;
}

export type OrderLine = { product_id?: string; name: string; variant_label?: string | null; quantity: number; unit_price_minor: number; line_total_minor: number };
export type OrderView = {
  order_number: number;
  status: string;
  currency: string;
  subtotal_minor: number;
  discount_minor?: number;
  promotion_code?: string | null;
  tax_minor: number;
  delivery_fee_minor: number;
  total_minor: number;
  items: OrderLine[];
  created_at: string;
  shipments?: import("@/components/parcels").Parcel[];
};
export type PlacedOrder = OrderView & { tracking_token: string };

export const storefrontCall = <T,>(host: string, path: string, opts: { method?: string; body?: unknown; orderToken?: string; shopperToken?: string } = {}) =>
  apiCall<T>(path, {
    method: opts.method,
    body: opts.body,
    headers: { "X-Storefront-Host": host, ...(opts.orderToken ? { "X-Order-Token": opts.orderToken } : {}), ...(opts.shopperToken ? { Authorization: `Bearer ${opts.shopperToken}` } : {}) },
  });

export async function fetchStorefrontAssistantEnabled(storefrontHost: string): Promise<boolean> {
  const r = await apiCall<{ enabled: boolean }>("/storefront/assistant", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok && r.data.enabled === true;
}

export async function fetchStorefrontSupportEnabled(storefrontHost: string): Promise<boolean> {
  const r = await apiCall<{ enabled: boolean }>("/storefront/support", { headers: { "X-Storefront-Host": storefrontHost } });
  return r.ok && r.data.enabled === true;
}
