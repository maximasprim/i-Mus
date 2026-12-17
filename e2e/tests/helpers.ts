import type { APIRequestContext } from "@playwright/test";

export const API = process.env.E2E_API_URL ?? "http://localhost:8000/api/v1";
export const WEB_PORT = process.env.E2E_WEB_PORT ?? "3000";
export const PASSWORD = "correct-horse-battery";

export type Shop = { slug: string; tenantId: string; token: string; email: string; productName: string };

async function ok<T>(res: Awaited<ReturnType<APIRequestContext["get"]>>, what: string): Promise<T> {
  if (!res.ok()) throw new Error(`${what} failed: ${res.status()} ${await res.text()}`);
  return (await res.json()) as T;
}

/** Registers an owner and builds a published shop with one stocked product, entirely through the API. */
export async function makeShop(request: APIRequestContext): Promise<Shop> {
  const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const slug = `e2e-${id}`;
  const email = `owner-${id}@example.com`;
  await ok(await request.post(`${API}/auth/register`, { data: { email, password: PASSWORD, full_name: "E2E Owner" } }), "register");
  const { access_token: token } = await ok<{ access_token: string }>(await request.post(`${API}/auth/login`, { data: { email, password: PASSWORD } }), "login");
  const h = { Authorization: `Bearer ${token}` };
  const { id: tenantId } = await ok<{ id: string }>(await request.post(`${API}/tenants`, { data: { name: `E2E Shop ${id}`, slug }, headers: h }), "create shop");
  await ok(await request.put(`${API}/tenants/${tenantId}/onboarding/profile`, {
    headers: h,
    data: { business_type: "agriculture", currency: "KES", timezone: "Africa/Nairobi", contact_email: email, contact_phone: "0712345678", county: "Nakuru", town: "Naivasha", tax_rate_bps: 1600 },
  }), "profile");
  const product = await ok<{ id: string }>(await request.post(`${API}/tenants/${tenantId}/products`, {
    headers: h, data: { name: "Fresh Tomatoes", slug: "tomatoes", price_minor: 15000, status: "published" },
  }), "product");
  await ok(await request.post(`${API}/tenants/${tenantId}/inventory/adjust`, { headers: h, data: { product_id: product.id, delta: 20 } }), "stock");
  await ok(await request.post(`${API}/tenants/${tenantId}/publish`, { headers: h }), "publish");
  return { slug, tenantId, token, email, productName: "Fresh Tomatoes" };
}

export const shopUrl = (slug: string, path = "/") => `http://${slug}.localhost:${WEB_PORT}${path}`;
