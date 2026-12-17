"use server";

import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { storefrontCall, type PlacedOrder } from "@/lib/api";
import { shopperToken } from "@/lib/shopper";
import { clampQty, getOrderToken, isSlug, lineKey, parseKey, readCart, saveOrderToken, writeCart, type Options } from "@/lib/cart";

const text = (fd: FormData, key: string): string => String(fd.get(key) ?? "").trim();
const host = async (): Promise<string> => (await headers()).get("host") ?? "";
function back(path: string, message: string): never {
  redirect(`${path}${path.includes("?") ? "&" : "?"}error=${encodeURIComponent(message)}`);
}

// Size/colour choices arrive as form fields named opt_<option name>.
function chosenOptions(fd: FormData): Options | null {
  const out: Options = {};
  for (const [k, v] of fd.entries()) if (k.startsWith("opt_") && typeof v === "string" && v.trim()) out[k.slice(4)] = v.trim();
  return Object.keys(out).length > 0 ? out : null;
}

export async function addToCart(fd: FormData): Promise<void> {
  const slug = text(fd, "slug");
  const qty = clampQty(Number(text(fd, "quantity") || 1));
  if (!isSlug(slug) || qty < 1) back("/", "Choose a quantity of at least 1.");
  const key = lineKey(slug, chosenOptions(fd));
  const cart = await readCart();
  cart[key] = clampQty((cart[key] ?? 0) + qty);
  await writeCart(cart);
  redirect("/cart");
}

export async function updateCart(fd: FormData): Promise<void> {
  const key = text(fd, "key") || text(fd, "slug");
  const qty = clampQty(Number(text(fd, "quantity")));
  const cart = await readCart();
  if (!isSlug(parseKey(key).slug)) back("/cart", "Unknown item.");
  if (qty < 1) delete cart[key];
  else cart[key] = qty;
  await writeCart(cart);
  redirect("/cart");
}

export async function placeOrder(fd: FormData): Promise<void> {
  const cart = await readCart();
  if (Object.keys(cart).length === 0) back("/cart", "Your cart is empty.");
  const method = text(fd, "method") === "delivery" ? "delivery" : "pickup";
  const email = text(fd, "email");
  const promo = text(fd, "promo_code");
  const r = await storefrontCall<PlacedOrder>(await host(), "/storefront/checkout", {
    method: "POST",
    shopperToken: await shopperToken(), // signed in: the order is added to My orders
    body: {
      items: Object.entries(cart).map(([key, quantity]) => {
        const { slug, options } = parseKey(key);
        return { product_slug: slug, quantity, ...(options ? { options } : {}) };
      }),
      customer_name: text(fd, "name"),
      customer_phone: text(fd, "phone"),
      ...(email ? { customer_email: email } : {}),
      ...(promo ? { promo_code: promo } : {}),
      delivery: {
        method,
        ...(method === "delivery" ? { county: text(fd, "county"), town: text(fd, "town") || null, address_line: text(fd, "address_line"), instructions: text(fd, "instructions") || null } : {}),
      },
    },
  });
  if (!r.ok) back("/checkout", r.message);
  else {
    await saveOrderToken(r.data.order_number, r.data.tracking_token);
    await writeCart({});
    redirect(`/orders/${r.data.order_number}`);
  }
}

export async function payForOrder(fd: FormData): Promise<void> {
  const number = Number(text(fd, "number"));
  if (!Number.isInteger(number) || number < 1) back("/", "Unknown order.");
  const token = await getOrderToken(number);
  if (!token) back(`/orders/${number}`, "We could not confirm this order belongs to this browser.");
  else {
    const phone = text(fd, "phone");
    const r = await storefrontCall(await host(), `/storefront/orders/${number}/pay`, { method: "POST", body: phone ? { phone } : {}, orderToken: token });
    if (!r.ok) back(`/orders/${number}`, r.message);
    redirect(`/orders/${number}?sent=1`);
  }
}

export async function applyAsVendor(fd: FormData): Promise<void> {
  const r = await storefrontCall<{ status: string }>(await host(), "/storefront/vendors/apply", {
    method: "POST",
    body: {
      name: text(fd, "name"), slug: text(fd, "slug").toLowerCase(), contact_email: text(fd, "contact_email"),
      contact_phone: text(fd, "contact_phone") || null, description: text(fd, "description"),
    },
  });
  if (!r.ok) back("/sell", r.message);
  else redirect("/sell?sent=1");
}

export async function reportProblem(fd: FormData): Promise<void> {
  const number = Number(text(fd, "number"));
  if (!Number.isInteger(number) || number < 1) back("/", "Unknown order.");
  const token = await getOrderToken(number);
  if (!token) back(`/orders/${number}`, "We could not confirm this order belongs to this browser.");
  else {
    const product = text(fd, "product_id");
    const r = await storefrontCall(await host(), `/storefront/orders/${number}/disputes`, {
      method: "POST", orderToken: token,
      body: { reason: text(fd, "reason"), message: text(fd, "message"), ...(product ? { product_id: product } : {}) },
    });
    if (!r.ok) back(`/orders/${number}`, r.message);
    redirect(`/orders/${number}?reported=1`);
  }
}
