"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { apiCall, IMAGE_MAX_BYTES } from "@/lib/api";
import { authed, clearToken, getRefreshToken, setToken } from "@/lib/session";

const text = (fd: FormData, key: string): string => String(fd.get(key) ?? "").trim();
// A function declaration with an explicit `never` return lets TypeScript treat every call as the end of that path.
function back(path: string, message: string): never {
  redirect(`${path}${path.includes("?") ? "&" : "?"}error=${encodeURIComponent(message)}`);
}

// ---------- auth ----------

async function signIn(email: string, password: string, failPath: string, otp?: string): Promise<void> {
  const r = await apiCall<{ access_token: string; refresh_token?: string }>("/auth/login", { method: "POST", body: { email, password, ...(otp ? { otp } : {}) } });
  if (!r.ok) {
    // The API says "mfa_required" only after the password was right; ask for the code on the next screen.
    if (r.status === 401 && r.message === "mfa_required") back(`${failPath}?mfa=1`, "Enter the 6-digit code from your authenticator app (or a recovery code), and your password again.");
    back(failPath, r.status === 401 ? (otp ? r.message : "Incorrect email or password.") : r.message);
  } else await setToken(r.data.access_token, r.data.refresh_token);
}

export async function login(fd: FormData): Promise<void> {
  await signIn(text(fd, "email"), String(fd.get("password") ?? ""), "/login", text(fd, "otp"));
  redirect("/dashboard");
}

export async function register(fd: FormData): Promise<void> {
  const password = String(fd.get("password") ?? "");
  const email = text(fd, "email");
  const r = await apiCall("/auth/register", { method: "POST", body: { email, password, full_name: text(fd, "full_name") } });
  if (!r.ok) back("/register", r.message);
  await signIn(email, password, "/login");
  redirect("/dashboard");
}

export async function forgotPassword(fd: FormData): Promise<void> {
  const r = await apiCall("/auth/forgot-password", { method: "POST", body: { email: text(fd, "email") } });
  if (!r.ok) back("/forgot-password", r.message);
  redirect("/forgot-password?ok=" + encodeURIComponent("If that email is registered, a reset link is on its way."));
}

export async function resetPassword(fd: FormData): Promise<void> {
  const token = text(fd, "token");
  const password = String(fd.get("password") ?? "");
  if (password !== String(fd.get("confirm") ?? "")) back(`/reset-password?token=${encodeURIComponent(token)}`, "The two passwords do not match.");
  const r = await apiCall("/auth/reset-password", { method: "POST", body: { token, new_password: password } });
  if (!r.ok) back(`/reset-password?token=${encodeURIComponent(token)}`, r.message);
  redirect("/login?ok=" + encodeURIComponent("Password changed. Sign in with your new password."));
}

export async function verifyEmail(fd: FormData): Promise<void> {
  const token = text(fd, "token");
  const r = await apiCall("/auth/verify-email", { method: "POST", body: { token } });
  if (!r.ok) back(`/verify-email?token=${encodeURIComponent(token)}`, r.message);
  redirect("/login?ok=" + encodeURIComponent("Email confirmed. You can sign in."));
}

export async function resendVerification(): Promise<void> {
  const r = await authed("/auth/resend-verification", { method: "POST" });
  if (!r.ok) back("/dashboard", r.message);
  redirect("/dashboard?ok=" + encodeURIComponent("If your email is not confirmed yet, a new link is on its way."));
}

export async function logout(): Promise<void> {
  const refresh = await getRefreshToken();
  if (refresh) await apiCall("/auth/logout", { method: "POST", body: { refresh_token: refresh } }); // ends it on the server too; failure must not block signing out
  await clearToken();
  redirect("/login");
}

export async function endSession(fd: FormData): Promise<void> {
  const r = await authed("/auth/sessions/revoke", { method: "POST", body: { family_id: text(fd, "family_id") } });
  if (!r.ok) back("/dashboard/security", r.message);
  redirect("/dashboard/security?ok=" + encodeURIComponent("Signed out on that device. It can keep working for up to 30 minutes if it was open."));
}

export async function endOtherSessions(): Promise<void> {
  const refresh = await getRefreshToken();
  if (!refresh) back("/dashboard/security", "Sign in again first.");
  const r = await authed("/auth/sessions/revoke-others", { method: "POST", body: { refresh_token: refresh } });
  if (!r.ok) back("/dashboard/security", r.message);
  redirect("/dashboard/security?ok=" + encodeURIComponent("Signed out everywhere else."));
}

export async function startPhoneCode(fd: FormData): Promise<void> {
  const r = await authed("/auth/phone/start", { method: "POST", body: { phone: text(fd, "phone") } });
  if (!r.ok) back("/dashboard/security", r.message);
  redirect("/dashboard/security?step=code&ok=" + encodeURIComponent("A code is on its way by text message."));
}

export async function verifyPhoneCode(fd: FormData): Promise<void> {
  const r = await authed("/auth/phone/verify", { method: "POST", body: { code: text(fd, "code") } });
  if (!r.ok) back("/dashboard/security?step=code", r.message);
  redirect("/dashboard/security?ok=" + encodeURIComponent("Phone number confirmed."));
}

// ---------- tenants ----------

export async function createTenant(fd: FormData): Promise<void> {
  const plan = text(fd, "plan_code");
  const r = await authed<{ id: string }>("/tenants", {
    method: "POST",
    body: { name: text(fd, "name"), slug: text(fd, "slug").toLowerCase(), ...(plan ? { plan_code: plan } : {}) },
  });
  if (!r.ok) back("/dashboard", r.message);
  else redirect(`/dashboard/${r.data.id}`);
}

export async function saveProfile(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const taxPercent = Number(text(fd, "tax_percent") || "0");
  if (!Number.isFinite(taxPercent) || taxPercent < 0 || taxPercent > 100) back(`/dashboard/${tenantId}`, "Tax rate must be between 0 and 100.");
  const r = await authed(`/tenants/${tenantId}/onboarding/profile`, {
    method: "PUT",
    body: {
      business_type: text(fd, "business_type"),
      currency: text(fd, "currency") || "KES",
      timezone: "Africa/Nairobi",
      contact_email: text(fd, "contact_email"),
      contact_phone: text(fd, "contact_phone"),
      county: text(fd, "county"),
      town: text(fd, "town") || null,
      tax_rate_bps: Math.round(taxPercent * 100),
    },
  });
  if (!r.ok) back(`/dashboard/${tenantId}`, r.message);
  else redirect(`/dashboard/${tenantId}?saved=1`);
}

export async function publishStore(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/publish`, { method: "POST" });
  if (!r.ok) back(`/dashboard/${tenantId}`, r.message);
  else redirect(`/dashboard/${tenantId}?saved=1`);
}

export async function unpublishStore(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/unpublish`, { method: "POST" });
  if (!r.ok) back(`/dashboard/${tenantId}`, r.message);
  else redirect(`/dashboard/${tenantId}?saved=1`);
}

// ---------- products ----------

/** "1,250.50" -> 125050 minor units. Returns null for anything that is not a plain non-negative amount. */
function toMinorUnits(input: string): number | null {
  const cleaned = input.replace(/,/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  return Math.round(Number(cleaned) * 100);
}

type AttrDef = { code: string; data_type: string };

/** "2.5" kilograms -> 2500 grams; "30" centimetres -> 300 mm. Empty means "not set"; anything else that is not a plain number is an error message. */
function measure(raw: string, factor: number): number | null | "bad" {
  const v = raw.replace(/,/g, "").trim();
  if (v === "") return null;
  if (!/^\d+(\.\d{1,3})?$/.test(v)) return "bad";
  const n = Math.round(Number(v) * factor);
  return n > 0 ? n : "bad";
}

/** The barcode, brand, price and size fields of the product form, as the API wants them. */
function productDetails(fd: FormData): { body: Record<string, unknown> } | { error: string } {
  const body: Record<string, unknown> = {
    barcode: text(fd, "barcode") || null, brand: text(fd, "brand") || null, manufacturer: text(fd, "manufacturer") || null,
  };
  for (const [field, key, label] of [["compare_at_price", "compare_at_price_minor", "Old price"], ["cost_price", "cost_price_minor", "Cost price"]] as const) {
    if (!fd.has(field)) continue;
    const raw = text(fd, field);
    if (raw === "") body[key] = null;
    else {
      const m = toMinorUnits(raw);
      if (m === null) return { error: `${label} must be a number such as 150 or 1,250.50.` };
      body[key] = m;
    }
  }
  const sizes = [["weight_kg", "weight_grams", 1000, "Weight"], ["length_cm", "length_mm", 10, "Length"], ["width_cm", "width_mm", 10, "Width"], ["height_cm", "height_mm", 10, "Height"]] as const;
  for (const [field, key, factor, label] of sizes) {
    const m = measure(text(fd, field), factor);
    if (m === "bad") return { error: `${label} must be a number above 0.` };
    body[key] = m;
  }
  return { body };
}

export async function createProduct(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const categoryId = text(fd, "category_id");
  const path = `/dashboard/${tenantId}/products`;
  const here = categoryId ? `${path}?category=${encodeURIComponent(categoryId)}` : path;
  const price = toMinorUnits(text(fd, "price"));
  if (price === null) back(here, "Enter the price as a number such as 150 or 1,250.50.");

  // Attribute inputs are named attr_<code>. The API validates every value against its definition;
  // this only reads the form, using the category's definitions to know which inputs to collect.
  const attributes: Record<string, string | boolean> = {};
  if (categoryId) {
    const defs = await authed<AttrDef[]>(`/tenants/${tenantId}/categories/${categoryId}/attributes`);
    if (!defs.ok) back(here, defs.message);
    else {
      for (const d of defs.data) {
        const key = `attr_${d.code}`;
        if (d.data_type === "boolean") attributes[d.code] = fd.get(key) === "on";
        else if (text(fd, key) !== "") attributes[d.code] = text(fd, key);
      }
    }
  }

  const r = await authed(`/tenants/${tenantId}/products`, {
    method: "POST",
    body: {
      name: text(fd, "name"),
      slug: text(fd, "slug").toLowerCase(),
      sku: text(fd, "sku") || null,
      description: text(fd, "description"),
      price_minor: price,
      category_id: categoryId || null,
      status: text(fd, "status") === "published" ? "published" : "draft",
      attributes,
    },
  });
  if (!r.ok) back(here, r.message);
  else redirect(`${path}?saved=1`);
}

export async function archiveProduct(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/products`;
  const r = await authed(`/tenants/${tenantId}/products/${text(fd, "product_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function updateProduct(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const price = toMinorUnits(text(fd, "price"));
  if (price === null) back(path, "Enter the price as a number such as 150 or 1,250.50.");
  const categoryId = text(fd, "category_id");
  const attributes: Record<string, string | boolean> = {};
  if (categoryId) {
    const defs = await authed<AttrDef[]>(`/tenants/${tenantId}/categories/${categoryId}/attributes`);
    if (!defs.ok) back(path, defs.message);
    else {
      for (const d of defs.data) {
        const key = `attr_${d.code}`;
        if (d.data_type === "boolean") attributes[d.code] = fd.get(key) === "on";
        else if (text(fd, key) !== "") attributes[d.code] = text(fd, key);
      }
    }
  }
  const status = text(fd, "status");
  const details = productDetails(fd);
  if ("error" in details) back(path, details.error);
  else {
  const r = await authed(`/tenants/${tenantId}/products/${productId}`, {
    method: "PATCH",
    body: {
      ...details.body,
      name: text(fd, "name"), sku: text(fd, "sku") || null, description: text(fd, "description"), price_minor: price,
      category_id: categoryId || null, ...(["draft", "published", "archived"].includes(status) ? { status } : {}), attributes,
      ...(fd.has("vendor_id") ? { vendor_id: text(fd, "vendor_id") || null } : {}),
      seo_title: text(fd, "seo_title") || null, seo_description: text(fd, "seo_description") || null,
      tags: text(fd, "tags").split(",").map((t) => t.trim()).filter(Boolean), keywords: text(fd, "keywords").split(",").map((t) => t.trim()).filter(Boolean),
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
  }
}

export async function uploadProductImage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const file = fd.get("photo");
  if (!(file instanceof File) || file.size === 0) back(path, "Choose a photo first.");
  else if (file.size > IMAGE_MAX_BYTES) back(path, "Photos can be at most 3 MB.");
  else {
    const r = await authed(`/tenants/${tenantId}/products/${productId}/images?alt=${encodeURIComponent(text(fd, "alt"))}`, {
      method: "POST", raw: { data: await file.arrayBuffer(), contentType: file.type || "application/octet-stream" },
    });
    if (!r.ok) back(path, r.message);
    else redirect(`${path}?saved=1`);
  }
}

export async function deleteProductImage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const r = await authed(`/tenants/${tenantId}/products/${productId}/images/${text(fd, "image_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function renameCategory(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const r = await authed(`/tenants/${tenantId}/categories/${text(fd, "category_id")}`, { method: "PATCH", body: { name: text(fd, "name") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteCategory(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const r = await authed(`/tenants/${tenantId}/categories/${text(fd, "category_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteAttribute(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const r = await authed(`/tenants/${tenantId}/attributes/${text(fd, "attribute_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- catalog setup ----------

export async function createCategory(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const parent = text(fd, "parent_id");
  const r = await authed(`/tenants/${tenantId}/categories`, {
    method: "POST",
    body: { name: text(fd, "name"), slug: text(fd, "slug").toLowerCase(), parent_id: parent || null },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function createAttribute(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const options = text(fd, "options").split(",").map((o) => o.trim()).filter(Boolean);
  const r = await authed(`/tenants/${tenantId}/attributes`, {
    method: "POST",
    body: {
      code: text(fd, "code").toLowerCase(),
      label: text(fd, "label"),
      data_type: text(fd, "data_type"),
      options: options.length > 0 ? options : null,
      unit: text(fd, "unit") || null,
      is_required: fd.get("is_required") === "on",
      is_filterable: fd.get("is_filterable") === "on",
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function attachAttribute(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/catalog`;
  const r = await authed(`/tenants/${tenantId}/categories/${text(fd, "category_id")}/attributes`, {
    method: "POST",
    body: { attribute_id: text(fd, "attribute_id") },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- platform admin ----------

export async function setTenantStatus(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/admin/tenants/${tenantId}`;
  const r = await authed(`/admin/tenants/${tenantId}/status`, { method: "PATCH", body: { status: text(fd, "status") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function createTenantForOwner(fd: FormData): Promise<void> {
  const path = "/admin/tenants";
  const plan = text(fd, "plan_code");
  const r = await authed<{ id: string }>("/admin/tenants", {
    method: "POST",
    body: { name: text(fd, "name"), slug: text(fd, "slug").toLowerCase(), owner_email: text(fd, "owner_email"), ...(plan ? { plan_code: plan } : {}) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`/admin/tenants/${r.data.id}?saved=1`);
}

export async function saveOverrides(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/admin/tenants/${tenantId}`;
  const features: Record<string, boolean> = {};
  for (const k of ["marketplace", "custom_domain"]) {
    const v = text(fd, `feature_${k}`);
    if (v === "on") features[k] = true;
    else if (v === "off") features[k] = false;
  }
  const limits: Record<string, number | null> = {};
  for (const k of ["max_products", "max_staff", "ai_requests_per_month"]) {
    const v = text(fd, `limit_${k}`);
    if (v === "") continue;
    if (v.toLowerCase() === "unlimited") limits[k] = null;
    else if (/^\d{1,8}$/.test(v)) limits[k] = Number(v);
    else back(path, "Limits must be whole numbers, or the word unlimited, or empty to follow the plan.");
  }
  const r = await authed(`/admin/tenants/${tenantId}/overrides`, { method: "PUT", body: { features, limits } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function assignPlan(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/admin/tenants/${tenantId}`;
  const r = await authed(`/admin/tenants/${tenantId}/plan`, {
    method: "PUT",
    body: { plan_code: text(fd, "plan_code"), status: text(fd, "status") || "active" },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- orders and inventory (staff) ----------

export async function transitionOrder(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const path = `/dashboard/${tenantId}/orders/${orderId}`;
  const note = text(fd, "note");
  const r = await authed(`/tenants/${tenantId}/orders/${orderId}/transition`, { method: "POST", body: { to: text(fd, "to"), ...(note ? { note } : {}) } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

/** Records a refund the shop has already sent by M-Pesa. Never sends money itself. */
export async function recordRefund(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const path = `/dashboard/${tenantId}/orders/${orderId}`;
  const amount = toMinorUnits(text(fd, "amount"));
  if (amount === null || amount < 100) back(path, "Enter the refunded amount in shillings, such as 150 or 1,250.");
  if (amount % 100 !== 0) back(path, "M-Pesa works in whole shillings. Enter an amount without cents.");
  const reason = text(fd, "reason");
  const r = await authed(`/tenants/${tenantId}/orders/${orderId}/refunds`, {
    method: "POST",
    body: {
      amount_minor: amount, mpesa_reference: text(fd, "mpesa_reference"),
      ...(reason ? { reason } : {}), restock: fd.get("restock") === "on",
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

/** Settles a payment held for review, after the person has checked the M-Pesa statement. */
export async function resolvePayment(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const path = `/dashboard/${tenantId}/orders/${orderId}`;
  const action = text(fd, "action") === "reject" ? "reject" : "confirm";
  const receipt = text(fd, "receipt");
  const r = await authed(`/tenants/${tenantId}/orders/${orderId}/payments/${text(fd, "attempt_id")}/resolve`, {
    method: "POST", body: { action, ...(action === "confirm" ? { receipt } : {}) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- copilot actions: propose, then confirm ----------

export async function proposeCopilotAction(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/copilot`;
  const kind = text(fd, "kind");
  let args: Record<string, unknown>;
  if (kind === "adjust_stock") {
    const qty = Number(text(fd, "quantity"));
    if (!Number.isInteger(qty) || qty < 1 || qty > 100_000) back(path, "Enter a whole number of units, at least 1.");
    const reason = text(fd, "reason");
    args = { product_id: text(fd, "product_id"), delta: (text(fd, "direction") === "remove" ? -1 : 1) * qty, ...(reason ? { reason } : {}) };
  } else if (kind === "set_product_status") {
    args = { product_id: text(fd, "product_id"), status: text(fd, "status") };
  } else {
    back(path, "Choose what to propose.");
  }
  const r = await authed(`/tenants/${tenantId}/ai/copilot/actions`, { method: "POST", body: { action: kind, args } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?proposed=1`);
}

export async function suggestCopilotAction(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/copilot`;
  const r = await authed<{ suggested: boolean; notice?: string; candidates?: { name: string }[] }>(`/tenants/${tenantId}/ai/copilot/suggest-action`, { method: "POST", body: { request: text(fd, "request") } });
  if (!r.ok) back(path, r.message);
  else if (!r.data.suggested) {
    const names = (r.data.candidates ?? []).map((c) => c.name).join(", ");
    back(path, `${r.data.notice ?? "No change was proposed."}${names ? ` Did you mean: ${names}?` : ""}`);
  } else redirect(`${path}?proposed=1`);
}

export async function decideCopilotAction(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/copilot`;
  const verb = text(fd, "decision") === "cancel" ? "cancel" : "confirm";
  const r = await authed(`/tenants/${tenantId}/ai/copilot/actions/${text(fd, "action_id")}/${verb}`, { method: "POST" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=${verb}`);
}

export async function setVendorPolicy(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors`;
  const r = await authed(`/tenants/${tenantId}/vendors/policy`, { method: "PUT", body: { require_verified_sellers: fd.get("require_verified_sellers") === "on" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function decideVendor(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors`;
  const commission = text(fd, "commission_percent");
  let bps: number | undefined;
  if (commission !== "") {
    const pct = Number(commission);
    if (!Number.isFinite(pct) || pct < 0 || pct > 50) back(path, "Enter the commission as a percentage between 0 and 50, such as 10 or 7.5.");
    bps = Math.round(pct * 100);
  }
  const note = text(fd, "note");
  const r = await authed(`/tenants/${tenantId}/vendors/${text(fd, "vendor_id")}/decision`, {
    method: "POST", body: { decision: text(fd, "decision"), ...(bps !== undefined ? { commission_bps: bps } : {}), ...(note ? { note } : {}) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setVendorCommission(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors`;
  const pct = Number(text(fd, "commission_percent"));
  if (!Number.isFinite(pct) || pct < 0 || pct > 50) back(path, "Enter the commission as a percentage between 0 and 50, such as 10 or 7.5.");
  const r = await authed(`/tenants/${tenantId}/vendors/${text(fd, "vendor_id")}/commission`, { method: "PATCH", body: { commission_bps: Math.round(pct * 100) } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- public website ----------

export async function sendInquiry(fd: FormData): Promise<void> {
  const r = await apiCall("/site/inquiries", {
    method: "POST",
    body: {
      name: text(fd, "name"), email: text(fd, "email"), phone: text(fd, "phone") || null, company: text(fd, "company") || null,
      message: text(fd, "message"), website: text(fd, "website"),
    },
  });
  if (!r.ok) back("/contact", r.message);
  else redirect("/contact?sent=1");
}

export async function saveSiteContent(fd: FormData): Promise<void> {
  const key = text(fd, "key");
  const path = `/admin/site?key=${encodeURIComponent(key)}`;
  let body: unknown;
  try {
    body = JSON.parse(String(fd.get("json") ?? ""));
  } catch {
    back(path, "That is not valid JSON. Check the commas and quotation marks.");
  }
  const r = await authed(`/admin/site/content/${encodeURIComponent(key)}`, { method: "PUT", body });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}&saved=1`);
}

export async function resetSiteContent(fd: FormData): Promise<void> {
  const key = text(fd, "key");
  const path = `/admin/site?key=${encodeURIComponent(key)}`;
  const r = await authed(`/admin/site/content/${encodeURIComponent(key)}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}&saved=1`);
}

export async function markInquiry(fd: FormData): Promise<void> {
  const r = await authed(`/admin/site/inquiries/${text(fd, "id")}?status=${text(fd, "status") === "new" ? "new" : "handled"}`, { method: "PATCH" });
  if (!r.ok) back("/admin/inquiries", r.message);
  else redirect("/admin/inquiries?saved=1");
}

export async function adjustStock(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/inventory`;
  const sign = text(fd, "direction") === "remove" ? -1 : 1;
  const qty = Number(text(fd, "quantity"));
  if (!Number.isInteger(qty) || qty < 1 || qty > 1_000_000) back(path, "Enter a whole number of units, at least 1.");
  const reason = text(fd, "reason");
  const r = await authed(`/tenants/${tenantId}/inventory/adjust`, {
    method: "POST",
    body: { product_id: text(fd, "product_id"), delta: sign * qty, ...(reason ? { reason } : {}) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- subscription billing and approval ----------

export async function createInvoice(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/billing`;
  const r = await authed(`/tenants/${tenantId}/billing/invoices`, { method: "POST", body: { plan_code: text(fd, "plan_code"), cycle: text(fd, "cycle") === "annual" ? "annual" : "monthly" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function payInvoice(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/billing`;
  const r = await authed(`/tenants/${tenantId}/billing/invoices/${text(fd, "invoice_id")}/pay`, { method: "POST", body: { phone: text(fd, "phone") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?sent=1`);
}

export async function approveTenant(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/admin/tenants/${tenantId}`;
  const r = await authed(`/admin/tenants/${tenantId}/${text(fd, "revoke") ? "revoke-approval" : "approve"}`, { method: "POST" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function resolveInvoice(fd: FormData): Promise<void> {
  const r = await authed(`/admin/invoices/${text(fd, "invoice_id")}/resolve`, {
    method: "POST", body: { action: text(fd, "action") === "reject" ? "reject" : "confirm", receipt: text(fd, "receipt") || null },
  });
  if (!r.ok) back("/admin/invoices", r.message);
  else redirect("/admin/invoices?saved=1");
}

// ---------- shipping zones ----------

function shillingsToMinor(input: string): number | null {
  return input === "" ? null : toMinorUnits(input);
}

export async function createShippingZone(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/shipping`;
  const fee = toMinorUnits(text(fd, "fee"));
  const freeOver = shillingsToMinor(text(fd, "free_over"));
  if (fee === null) back(path, "Enter the delivery fee as a number such as 200 or 350.50.");
  if (freeOver === null && text(fd, "free_over") !== "") back(path, "Enter the free-delivery amount as a number, or leave it empty.");
  const counties = fd.getAll("counties").map(String);
  if (counties.length === 0) back(path, "Choose at least one county.");
  const r = await authed(`/tenants/${tenantId}/shipping-zones`, {
    method: "POST",
    body: {
      name: text(fd, "name"), counties, fee_minor: fee, free_over_minor: freeOver,
      min_days: Number(text(fd, "min_days") || "1"), max_days: Number(text(fd, "max_days") || "3"),
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setShippingZoneActive(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/shipping`;
  const r = await authed(`/tenants/${tenantId}/shipping-zones/${text(fd, "zone_id")}`, { method: "PATCH", body: { is_active: text(fd, "active") === "1" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteShippingZone(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/shipping`;
  const r = await authed(`/tenants/${tenantId}/shipping-zones/${text(fd, "zone_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- product variants ----------

export async function createVariant(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const options: Record<string, string> = {};
  for (const i of [1, 2, 3]) {
    const name = text(fd, `opt_name_${i}`);
    const value = text(fd, `opt_value_${i}`);
    if (name || value) options[name] = value;
  }
  const priceText = text(fd, "price");
  const price = priceText === "" ? null : toMinorUnits(priceText);
  if (priceText !== "" && price === null) back(path, "Enter the price as a number such as 1500 or 1500.50.");
  const r = await authed(`/tenants/${tenantId}/products/${productId}/variants`, {
    method: "POST", body: { options, sku: text(fd, "sku") || null, price_minor: price },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setVariantActive(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const r = await authed(`/tenants/${tenantId}/products/${productId}/variants/${text(fd, "variant_id")}`, {
    method: "PATCH", body: { is_active: text(fd, "active") === "1" },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteVariant(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const r = await authed(`/tenants/${tenantId}/products/${productId}/variants/${text(fd, "variant_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function adjustVariantStock(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const productId = text(fd, "product_id");
  const path = `/dashboard/${tenantId}/products/${productId}`;
  const delta = Number(text(fd, "delta"));
  if (!Number.isInteger(delta) || delta === 0) back(path, "Enter a whole number of units to add (or a negative number to remove).");
  const r = await authed(`/tenants/${tenantId}/inventory/adjust`, {
    method: "POST", body: { product_id: productId, variant_id: text(fd, "variant_id"), delta, reason: text(fd, "reason") || null },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- suppliers and purchase orders ----------

export async function createSupplier(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/purchasing`;
  const email = text(fd, "email");
  const r = await authed(`/tenants/${tenantId}/suppliers`, {
    method: "POST", body: { name: text(fd, "name"), phone: text(fd, "phone") || null, ...(email ? { email } : {}), notes: text(fd, "notes") },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function createPurchaseOrder(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/purchasing/new`;
  const lines: { product_id: string; variant_id: string | null; quantity: number; unit_cost_minor: number }[] = [];
  for (let i = 1; i <= 8; i++) {
    const pick = text(fd, `item_${i}`);
    if (!pick) continue;
    const [productId, variantId] = pick.split(":");
    const qty = Number(text(fd, `qty_${i}`));
    const cost = toMinorUnits(text(fd, `cost_${i}`));
    if (!Number.isInteger(qty) || qty < 1) back(path, `Line ${i}: enter how many you are buying.`);
    if (cost === null) back(path, `Line ${i}: enter the unit cost as a number such as 80 or 80.50.`);
    if (!productId) back(path, `Line ${i}: choose a product.`);
    lines.push({ product_id: productId as string, variant_id: variantId || null, quantity: qty, unit_cost_minor: cost as number });
  }
  if (lines.length === 0) back(path, "Add at least one product.");
  const expected = text(fd, "expected_date");
  const r = await authed<{ id: string }>(`/tenants/${tenantId}/purchase-orders`, {
    method: "POST", body: { supplier_id: text(fd, "supplier_id"), expected_date: expected || null, notes: text(fd, "notes"), lines },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`/dashboard/${tenantId}/purchasing/${r.data.id}?saved=1`);
}

export async function transitionPurchaseOrder(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const poId = text(fd, "po_id");
  const path = `/dashboard/${tenantId}/purchasing/${poId}`;
  const r = await authed(`/tenants/${tenantId}/purchase-orders/${poId}/transition`, { method: "POST", body: { to: text(fd, "to") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function receivePurchaseOrder(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const poId = text(fd, "po_id");
  const path = `/dashboard/${tenantId}/purchasing/${poId}`;
  const lines: { line_id: string; quantity: number }[] = [];
  for (const [key, value] of fd.entries()) {
    if (!key.startsWith("recv_") || typeof value !== "string" || value.trim() === "") continue;
    const qty = Number(value);
    if (!Number.isInteger(qty) || qty < 0) back(path, "Enter whole numbers of units that arrived.");
    if (qty > 0) lines.push({ line_id: key.slice(5), quantity: qty });
  }
  if (lines.length === 0) back(path, "Enter how many units arrived on at least one line.");
  const r = await authed(`/tenants/${tenantId}/purchase-orders/${poId}/receive`, { method: "POST", body: { lines } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- promotions ----------

export async function createPromotion(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/promotions`;
  const kind = text(fd, "kind") === "fixed" ? "fixed" : "percent";
  const raw = text(fd, "value");
  // Percent is typed as e.g. 10 or 7.5 and sent as basis points; a fixed amount is typed in shillings.
  const value = kind === "percent" ? (/^\d+(\.\d{1,2})?$/.test(raw) ? Math.round(Number(raw) * 100) : null) : toMinorUnits(raw);
  if (value === null) back(path, kind === "percent" ? "Enter the percentage as a number such as 10 or 7.5." : "Enter the amount as a number such as 200.");
  const min = text(fd, "min_subtotal") === "" ? 0 : toMinorUnits(text(fd, "min_subtotal"));
  if (min === null) back(path, "Enter the minimum spend as a number such as 1000.");
  const intOrNull = (key: string): number | null => (text(fd, key) === "" ? null : Number(text(fd, key)));
  const endsAt = text(fd, "ends_at");
  const r = await authed(`/tenants/${tenantId}/promotions`, {
    method: "POST",
    body: {
      code: text(fd, "code"), kind, value, min_subtotal_minor: min,
      max_uses: intOrNull("max_uses"), per_customer_limit: intOrNull("per_customer_limit"),
      ends_at: endsAt ? new Date(`${endsAt}T23:59:59+03:00`).toISOString() : null, // end of that day, Kenya time
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setPromotionActive(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/promotions`;
  const r = await authed(`/tenants/${tenantId}/promotions/${text(fd, "promotion_id")}`, { method: "PATCH", body: { is_active: text(fd, "active") === "1" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- storefront theme ----------

export async function saveTheme(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/theme`;
  const r = await authed(`/tenants/${tenantId}/storefront/theme`, {
    method: "PUT",
    body: {
      preset: text(fd, "preset"), accent: text(fd, "accent"), grid_columns: Number(text(fd, "grid_columns")),
      title: text(fd, "title"), tagline: text(fd, "tagline"), announcement: text(fd, "announcement"), footer: text(fd, "footer"),
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setShopperAssistant(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/theme`;
  const r = await authed(`/tenants/${tenantId}/storefront/assistant`, { method: "PUT", body: { enabled: text(fd, "enabled") === "true" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- risk flags ----------

export async function reviewRiskFlag(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/risk`;
  const r = await authed(`/tenants/${tenantId}/risk/reviews`, {
    method: "POST", body: { subject_key: text(fd, "subject_key"), status: text(fd, "status"), note: text(fd, "note") },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- support assistant ----------

export async function saveSupportArticle(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const id = text(fd, "article_id");
  const path = `/dashboard/${tenantId}/support`;
  const r = await authed(id ? `/tenants/${tenantId}/support/articles/${id}` : `/tenants/${tenantId}/support/articles`, {
    method: id ? "PUT" : "POST", body: { title: text(fd, "title"), body: String(fd.get("body") ?? ""), published: fd.get("published") === "on" },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteSupportArticle(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/support`;
  const r = await authed(`/tenants/${tenantId}/support/articles/${text(fd, "article_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setSupportAssistant(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/support`;
  const r = await authed(`/tenants/${tenantId}/support/settings`, { method: "PUT", body: { enabled: text(fd, "enabled") === "true" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function setSupportRequestStatus(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/support`;
  const r = await authed(`/tenants/${tenantId}/support/requests/${text(fd, "request_id")}`, { method: "PATCH", body: { status: text(fd, "status") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- customers ----------

export async function updateCustomer(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const customerId = text(fd, "customer_id");
  const path = `/dashboard/${tenantId}/customers/${customerId}`;
  const email = text(fd, "email");
  const tags = text(fd, "tags").split(",").map((t) => t.trim()).filter(Boolean);
  const r = await authed(`/tenants/${tenantId}/customers/${customerId}`, {
    method: "PATCH",
    body: {
      name: text(fd, "name"), notes: String(fd.get("notes") ?? ""), tags, marketing_opt_in: fd.get("marketing_opt_in") === "on",
      ...(email ? { email } : { clear_email: true }),
    },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- shop pages (about, shipping, returns...) ----------

export async function saveShopPage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const key = text(fd, "key");
  const path = `/dashboard/${tenantId}/pages?key=${encodeURIComponent(key)}`;
  let body: unknown;
  try {
    body = JSON.parse(String(fd.get("json") ?? ""));
  } catch {
    back(path, "That is not valid JSON. Check the commas and quotation marks.");
  }
  const r = await authed(`/tenants/${tenantId}/storefront/pages/${encodeURIComponent(key)}`, { method: "PUT", body });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}&saved=1`);
}

export async function removeShopPage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const key = text(fd, "key");
  const path = `/dashboard/${tenantId}/pages?key=${encodeURIComponent(key)}`;
  const r = await authed(`/tenants/${tenantId}/storefront/pages/${encodeURIComponent(key)}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}&saved=1`);
}

// ---------- seller payouts ----------

export async function createPayout(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors/payouts`;
  const r = await authed(`/tenants/${tenantId}/vendors/payouts`, { method: "POST", body: { vendor_id: text(fd, "vendor_id"), from: text(fd, "from"), to: text(fd, "to") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function markPayoutPaid(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors/payouts`;
  const r = await authed(`/tenants/${tenantId}/vendors/payouts/${text(fd, "payout_id")}/paid`, { method: "POST", body: { reference: text(fd, "reference") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function sendPayoutMpesa(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors/payouts`;
  // The person types the amount in shillings; the API compares it with the saved payout and refuses a mismatch.
  const shillings = Number(text(fd, "confirm_amount"));
  if (!Number.isFinite(shillings) || shillings <= 0) back(path, "Type the amount you are about to send.");
  const r = await authed(`/tenants/${tenantId}/vendors/payouts/${text(fd, "payout_id")}/send-mpesa`, { method: "POST", body: { confirm_net_minor: Math.round(shillings * 100) } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function resolveDisbursement(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors/payouts`;
  const outcome = text(fd, "outcome");
  const r = await authed(`/tenants/${tenantId}/vendors/disbursements/${text(fd, "disbursement_id")}/resolve`, { method: "POST", body: { outcome, reference: text(fd, "reference") || null } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function cancelPayout(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors/payouts`;
  const r = await authed(`/tenants/${tenantId}/vendors/payouts/${text(fd, "payout_id")}/cancel`, { method: "POST" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- seller logins ----------

export async function linkSellerLogin(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors`;
  const r = await authed(`/tenants/${tenantId}/vendors/${text(fd, "vendor_id")}/login`, { method: "POST", body: { email: text(fd, "email") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function unlinkSellerLogin(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/vendors`;
  const r = await authed(`/tenants/${tenantId}/vendors/${text(fd, "vendor_id")}/login`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- disputes ----------

export async function resolveDispute(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/disputes`;
  const r = await authed(`/tenants/${tenantId}/disputes/${text(fd, "dispute_id")}/resolve`, { method: "POST", body: { outcome: text(fd, "outcome"), note: text(fd, "note") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function replyToDispute(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const r = await authed(`/tenants/${tenantId}/seller/disputes/${text(fd, "dispute_id")}/reply`, { method: "POST", body: { message: text(fd, "message") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function sellerAddProduct(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const price = Number(text(fd, "price"));
  if (!Number.isFinite(price) || price < 0) back(path, "Enter the price in shillings, such as 250 or 99.50.");
  const r = await authed(`/tenants/${tenantId}/seller/products`, {
    method: "POST", body: { name: text(fd, "name"), slug: text(fd, "slug").toLowerCase(), description: text(fd, "description"), price_minor: Math.round(price * 100) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function sellerEditProduct(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const price = Number(text(fd, "price"));
  if (!Number.isFinite(price) || price < 0) back(path, "Enter the price in shillings, such as 250 or 99.50.");
  const r = await authed(`/tenants/${tenantId}/seller/products/${text(fd, "product_id")}`, {
    method: "PATCH", body: { name: text(fd, "name"), description: text(fd, "description"), price_minor: Math.round(price * 100) },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- shop logo ----------

export async function uploadLogo(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/theme`;
  const file = fd.get("logo");
  if (!(file instanceof File) || file.size === 0) back(path, "Choose an image first.");
  else if (file.size > 1024 * 1024) back(path, "The logo can be at most 1 MB.");
  else {
    const r = await authed(`/tenants/${tenantId}/storefront/logo`, { method: "PUT", raw: { data: await file.arrayBuffer(), contentType: file.type || "application/octet-stream" } });
    if (!r.ok) back(path, r.message);
    else redirect(`${path}?saved=1`);
  }
}

export async function removeLogo(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/theme`;
  const r = await authed(`/tenants/${tenantId}/storefront/logo`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function sellerPartStatus(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const note = text(fd, "note");
  const r = await authed(`/tenants/${tenantId}/seller/orders/${text(fd, "part_id")}/status`, { method: "POST", body: { to: text(fd, "to"), ...(note ? { note } : {}) } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- seller verification documents ----------

export async function uploadSellerDocument(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const file = fd.get("document");
  if (!(file instanceof File) || file.size === 0) back(path, "Choose a file first.");
  else if (file.size > 3 * 1024 * 1024) back(path, "Documents can be at most 3 MB.");
  else {
    const r = await authed(`/tenants/${tenantId}/seller/documents?kind=${encodeURIComponent(text(fd, "kind"))}&filename=${encodeURIComponent(file.name)}`, {
      method: "POST", raw: { data: await file.arrayBuffer(), contentType: file.type || "application/octet-stream" },
    });
    if (!r.ok) back(path, r.message);
    else redirect(`${path}?saved=1`);
  }
}

export async function deleteSellerDocument(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/seller`;
  const r = await authed(`/tenants/${tenantId}/seller/documents/${text(fd, "document_id")}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function reviewSellerDocument(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const vendorId = text(fd, "vendor_id");
  const path = `/dashboard/${tenantId}/vendors/${vendorId}/documents`;
  const r = await authed(`/tenants/${tenantId}/vendors/${vendorId}/documents/${text(fd, "document_id")}/review`, { method: "POST", body: { decision: text(fd, "decision"), note: text(fd, "note") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- homepage layout, templates, image slots ----------

export async function applyStoreTemplate(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/homepage`;
  const r = await authed(`/tenants/${tenantId}/storefront/templates/${encodeURIComponent(text(fd, "template"))}/apply`, { method: "POST" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function saveHomepage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/homepage`;
  const sections = Array.from({ length: 8 }, (_, i) => {
    const type = text(fd, `sec_type_${i}`);
    const title = text(fd, `sec_title_${i}`);
    const body = String(fd.get(`sec_body_${i}`) ?? "").trim();
    const order = Number(text(fd, `sec_order_${i}`)) || i + 1;
    const section =
      type === "all_products" ? { type, title } :
      type === "featured_products" ? { type, title, product_slugs: text(fd, `sec_slugs_${i}`).split(",").map((x) => x.trim().toLowerCase()).filter(Boolean) } :
      type === "banner" ? { type, text: body, label: text(fd, `sec_label_${i}`), href: text(fd, `sec_href_${i}`) } :
      type === "text" ? { type, heading: title, body } : null;
    return { order, i, section };
  }).filter((x) => x.section !== null).sort((a, b) => a.order - b.order || a.i - b.i).map((x) => x.section);
  const rows = (prefix: string, n: number) =>
    Array.from({ length: n }, (_, i) => ({ label: text(fd, `${prefix}_label_${i}`), href: text(fd, `${prefix}_href_${i}`) })).filter((x) => x.label || x.href);
  const headline = text(fd, "hero_headline");
  const body = {
    hero: headline ? { headline, subline: text(fd, "hero_subline"), button_label: text(fd, "hero_button_label"), button_href: text(fd, "hero_button_href") } : null,
    sections, nav: rows("nav", 6), footer_links: rows("footer", 8), seo_title: text(fd, "seo_title"), seo_description: text(fd, "seo_description"),
  };
  const r = await authed(`/tenants/${tenantId}/storefront/layout`, { method: "PUT", body });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function uploadShopImage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const kind = text(fd, "kind");
  const path = `/dashboard/${tenantId}/homepage`;
  const file = fd.get("image");
  if (!(file instanceof File) || file.size === 0) back(path, "Choose an image first.");
  else if (file.size > 2 * 1024 * 1024) back(path, "That image is too large.");
  else {
    const r = await authed(`/tenants/${tenantId}/storefront/images/${encodeURIComponent(kind)}`, { method: "PUT", raw: { data: await file.arrayBuffer(), contentType: file.type || "application/octet-stream" } });
    if (!r.ok) back(path, r.message);
    else redirect(`${path}?saved=1`);
  }
}

export async function removeShopImage(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/homepage`;
  const r = await authed(`/tenants/${tenantId}/storefront/images/${encodeURIComponent(text(fd, "kind"))}`, { method: "DELETE" });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function decideReview(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const status = ["pending", "published", "rejected"].includes(text(fd, "status")) ? text(fd, "status") : "pending";
  const path = `/dashboard/${tenantId}/reviews?status=${status}`;
  const r = await authed(`/tenants/${tenantId}/reviews/${text(fd, "review_id")}/decision`, { method: "POST", body: { action: text(fd, "action") } });
  if (!r.ok) back(path, r.message);
  else redirect(path);
}

export async function replyToReview(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const status = ["pending", "published", "rejected"].includes(text(fd, "status")) ? text(fd, "status") : "published";
  const path = `/dashboard/${tenantId}/reviews?status=${status}`;
  const r = await authed(`/tenants/${tenantId}/reviews/${text(fd, "review_id")}/reply`, { method: "POST", body: { reply: String(fd.get("reply") ?? "") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}&saved=1`);
}

export async function saveReviewSettings(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/reviews`;
  const r = await authed(`/tenants/${tenantId}/reviews/settings`, { method: "PUT", body: { auto_publish: text(fd, "auto_publish") === "on" } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---------- webhooks (owner only) ----------

const hooksPath = (tenantId: string) => `/dashboard/${tenantId}/webhooks`;

async function flashSecret(secret: string): Promise<void> {
  // Shown once on the next page view. Short-lived and httpOnly so it never sits in a URL or the page history.
  (await cookies()).set("wh_secret", secret, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/dashboard", maxAge: 30 });
}

export async function createWebhook(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed<{ secret: string }>(`/tenants/${tenantId}/webhooks`, { method: "POST", body: { url: text(fd, "url"), events: fd.getAll("events").map(String) } });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else {
    await flashSecret(r.data.secret);
    redirect(`${hooksPath(tenantId)}?created=1`);
  }
}

export async function rotateWebhookSecret(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed<{ secret: string }>(`/tenants/${tenantId}/webhooks/${text(fd, "id")}/rotate-secret`, { method: "POST" });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else {
    await flashSecret(r.data.secret);
    redirect(`${hooksPath(tenantId)}?created=1`);
  }
}

export async function setWebhookActive(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/webhooks/${text(fd, "id")}`, { method: "PATCH", body: { is_active: text(fd, "active") === "1" } });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else redirect(hooksPath(tenantId));
}

export async function deleteWebhook(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/webhooks/${text(fd, "id")}`, { method: "DELETE" });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else redirect(hooksPath(tenantId));
}

export async function testWebhook(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/webhooks/${text(fd, "id")}/test`, { method: "POST" });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else redirect(`${hooksPath(tenantId)}?tested=1`);
}

export async function retryWebhookDelivery(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const r = await authed(`/tenants/${tenantId}/webhooks/deliveries/${text(fd, "delivery_id")}/retry`, { method: "POST" });
  if (!r.ok) back(hooksPath(tenantId), r.message);
  else redirect(hooksPath(tenantId));
}

// ---- Shipments ----
const orderPath = (tenantId: string, orderId: string) => `/dashboard/${tenantId}/orders/${orderId}`;

export async function addShipment(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const body: Record<string, unknown> = { carrier: text(fd, "carrier"), notify: fd.get("notify") === "on" };
  for (const k of ["tracking_number", "tracking_url", "note"]) if (text(fd, k)) body[k] = text(fd, k);
  const r = await authed(`/tenants/${tenantId}/orders/${orderId}/shipments`, { method: "POST", body });
  if (!r.ok) back(orderPath(tenantId, orderId), r.message);
  else redirect(`${orderPath(tenantId, orderId)}?saved=1`);
}

export async function markShipmentDelivered(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const r = await authed(`/tenants/${tenantId}/shipments/${text(fd, "id")}`, { method: "PATCH", body: { status: "delivered" } });
  if (!r.ok) back(orderPath(tenantId, orderId), r.message);
  else redirect(`${orderPath(tenantId, orderId)}?saved=1`);
}

export async function removeShipment(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const orderId = text(fd, "order_id");
  const r = await authed(`/tenants/${tenantId}/shipments/${text(fd, "id")}`, { method: "DELETE" });
  if (!r.ok) back(orderPath(tenantId, orderId), r.message);
  else redirect(`${orderPath(tenantId, orderId)}?saved=1`);
}

// ---- Platform settings and feature flags (superadmin; the API enforces it) ----
const SETTINGS = "/admin/settings";
const flag = (fd: FormData, k: string) => fd.get(k) === "on";

export async function savePlatformSetting(fd: FormData): Promise<void> {
  const key = text(fd, "key");
  let body: Record<string, unknown>;
  if (key === "maintenance") body = { enabled: flag(fd, "enabled"), message: text(fd, "message") };
  else if (key === "signups_open") body = { open: flag(fd, "open") };
  else if (key === "announcement") body = { active: flag(fd, "active"), level: text(fd, "level") || "info", text: text(fd, "text"), until: text(fd, "until") || null };
  else if (key === "currencies") {
    const supported = text(fd, "supported").split(/[\s,]+/).map((c) => c.toUpperCase()).filter(Boolean);
    body = { supported, default: text(fd, "default").toUpperCase() };
  } else back(SETTINGS, "Unknown setting.");
  const r = await authed(`/admin/settings/${encodeURIComponent(key)}`, { method: "PUT", body });
  if (!r.ok) back(SETTINGS, r.message);
  else redirect(`${SETTINGS}?saved=1`);
}

export async function savePlatformFlag(fd: FormData): Promise<void> {
  const key = text(fd, "key");
  const ids = (k: string) => text(fd, k).split(/[\s,]+/).filter(Boolean);
  const r = await authed(`/admin/flags/${encodeURIComponent(key)}`, {
    method: "PUT",
    body: { description: text(fd, "description"), enabled: flag(fd, "enabled"), rollout_pct: Number.parseInt(text(fd, "rollout_pct") || "0", 10) || 0, allow_tenants: ids("allow_tenants"), deny_tenants: ids("deny_tenants") },
  });
  if (!r.ok) back(SETTINGS, r.message);
  else redirect(`${SETTINGS}?saved=1`);
}

export async function deletePlatformFlag(fd: FormData): Promise<void> {
  const r = await authed(`/admin/flags/${encodeURIComponent(text(fd, "key"))}`, { method: "DELETE" });
  if (!r.ok) back(SETTINGS, r.message);
  else redirect(`${SETTINGS}?saved=1`);
}

// ---- Unpaid-order reminders ----
export async function saveAbandonedSettings(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/unpaid`;
  const r = await authed(`/tenants/${tenantId}/abandoned/settings`, { method: "PUT", body: { enabled: fd.get("enabled") === "on", delay_minutes: Number.parseInt(text(fd, "delay_minutes") || "30", 10) || 30 } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---- Loyalty and referrals (staff) ----
export async function saveLoyaltySettings(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/loyalty`;
  const n = (k: string) => Number.parseInt(text(fd, k) || "0", 10) || 0;
  const r = await authed(`/tenants/${tenantId}/loyalty/settings`, {
    method: "PUT",
    body: { enabled: fd.get("enabled") === "on", earn_pct: n("earn_pct"), min_redeem_points: n("min_redeem_points"), referrals_enabled: fd.get("referrals_enabled") === "on", referrer_points: n("referrer_points"), referred_points: n("referred_points"), referrer_monthly_cap: n("referrer_monthly_cap") },
  });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function adjustLoyaltyPoints(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/loyalty`;
  const r = await authed(`/tenants/${tenantId}/loyalty/adjust`, { method: "POST", body: { email: text(fd, "email"), points: Number.parseInt(text(fd, "points") || "0", 10) || 0, note: text(fd, "note") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

// ---- Privacy: erasing a customer, retention, deleting your own staff account ----
export async function eraseCustomer(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const customerId = text(fd, "customer_id");
  const path = `/dashboard/${tenantId}/customers/${customerId}`;
  const r = await authed(`/tenants/${tenantId}/customers/${customerId}/erase`, { method: "POST", body: { confirm: fd.get("confirm") === "on", reason: text(fd, "reason") } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function saveRetention(fd: FormData): Promise<void> {
  const tenantId = text(fd, "tenant_id");
  const path = `/dashboard/${tenantId}/privacy`;
  const r = await authed(`/tenants/${tenantId}/privacy`, { method: "PUT", body: { pii_retention_months: Number.parseInt(text(fd, "pii_retention_months") || "0", 10) || 0 } });
  if (!r.ok) back(path, r.message);
  else redirect(`${path}?saved=1`);
}

export async function deleteMyAccount(fd: FormData): Promise<void> {
  const r = await authed("/auth/me/delete", { method: "POST", body: { password: String(fd.get("password") ?? ""), confirm: fd.get("confirm") === "on" } });
  if (!r.ok) back("/dashboard/security", r.message);
  await clearToken();
  redirect("/login");
}
