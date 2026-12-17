"use server";

import { redirect } from "next/navigation";
import { storefrontCall } from "@/lib/api";
import { asShopper, clearShopperToken, host, setShopperToken } from "@/lib/shopper";

const text = (fd: FormData, key: string): string => String(fd.get(key) ?? "").trim();
const raw = (fd: FormData, key: string): string => String(fd.get(key) ?? ""); // passwords keep their spaces
function back(path: string, message: string): never {
  redirect(`${path}?error=${encodeURIComponent(message)}`);
}
// Only same-shop paths are allowed as the place to return to.
const safeBack = (v: string): string => (/^\/[a-z0-9/_-]*$/i.test(v) && !v.startsWith("//") ? v : "/account");

type Signed = { token: string; account: { id: string } };

export async function signUp(fd: FormData): Promise<void> {
  const r = await storefrontCall<Signed>(await host(), "/storefront/account/register", {
    method: "POST", body: { email: text(fd, "email"), password: raw(fd, "password"), name: text(fd, "name"), ...(text(fd, "phone") ? { phone: text(fd, "phone") } : {}), ...(text(fd, "referral_code") ? { referral_code: text(fd, "referral_code") } : {}) },
  });
  if (!r.ok) back("/account/register", r.message);
  else {
    await setShopperToken(r.data.token);
    redirect(safeBack(text(fd, "next")));
  }
}

export async function signIn(fd: FormData): Promise<void> {
  const r = await storefrontCall<Signed>(await host(), "/storefront/account/login", { method: "POST", body: { email: text(fd, "email"), password: raw(fd, "password") } });
  if (!r.ok) back("/account/login", r.message);
  else {
    await setShopperToken(r.data.token);
    redirect(safeBack(text(fd, "next")));
  }
}

export async function signOut(): Promise<void> {
  await clearShopperToken();
  redirect("/");
}

export async function signOutEverywhere(): Promise<void> {
  await asShopper("/storefront/account/sign-out-everywhere", { method: "POST" });
  await clearShopperToken();
  redirect("/account/login");
}

export async function forgotPassword(fd: FormData): Promise<void> {
  const r = await storefrontCall(await host(), "/storefront/account/forgot", { method: "POST", body: { email: text(fd, "email") } });
  if (!r.ok) back("/account/forgot", r.message);
  redirect("/account/forgot?sent=1");
}

export async function resetPassword(fd: FormData): Promise<void> {
  const token = text(fd, "token");
  const r = await storefrontCall<Signed>(await host(), "/storefront/account/reset", { method: "POST", body: { token, new_password: raw(fd, "password") } });
  if (!r.ok) redirect(`/account/reset?token=${encodeURIComponent(token)}&error=${encodeURIComponent(r.message)}`);
  else {
    await setShopperToken(r.data.token);
    redirect("/account");
  }
}

export async function saveProfile(fd: FormData): Promise<void> {
  const r = await asShopper("/storefront/account/me", { method: "PATCH", body: { name: text(fd, "name"), phone: text(fd, "phone") } });
  if (!r.ok) back("/account", r.message);
  redirect("/account?saved=1");
}

export async function changePassword(fd: FormData): Promise<void> {
  const r = await asShopper<{ token: string }>("/storefront/account/password", { method: "POST", body: { current_password: raw(fd, "current_password"), new_password: raw(fd, "new_password") } });
  if (!r.ok) back("/account", r.message);
  else {
    await setShopperToken(r.data.token);
    redirect("/account?saved=1");
  }
}

export async function addAddress(fd: FormData): Promise<void> {
  const r = await asShopper("/storefront/account/addresses", {
    method: "POST",
    body: { label: text(fd, "label"), name: text(fd, "name"), phone: text(fd, "phone"), county: text(fd, "county"), town: text(fd, "town"), address_line: text(fd, "address_line"), instructions: text(fd, "instructions") },
  });
  if (!r.ok) back("/account", r.message);
  redirect("/account?saved=1");
}

export async function removeAddress(fd: FormData): Promise<void> {
  const id = text(fd, "id");
  if (/^[0-9a-f-]{36}$/i.test(id)) await asShopper(`/storefront/account/addresses/${id}`, { method: "DELETE" });
  redirect("/account");
}

export async function setWishlist(fd: FormData): Promise<void> {
  const slug = text(fd, "slug");
  const next = safeBack(text(fd, "next") || "/account/wishlist");
  if (!/^[a-z0-9][a-z0-9-]{0,199}$/.test(slug)) redirect(next);
  const adding = text(fd, "on") === "1";
  const r = await asShopper(`/storefront/account/wishlist/${slug}`, { method: adding ? "PUT" : "DELETE" });
  if (!r.ok && r.status === 401) redirect(`/account/login?next=${encodeURIComponent(next)}`);
  redirect(next);
}

export async function deleteAccount(fd: FormData): Promise<void> {
  const r = await asShopper("/storefront/account", { method: "DELETE", body: { password: raw(fd, "password") } });
  if (!r.ok) back("/account", r.message);
  await clearShopperToken();
  redirect("/?account_deleted=1");
}

export async function submitReview(fd: FormData): Promise<void> {
  const slug = text(fd, "slug");
  if (!/^[a-z0-9][a-z0-9-]{0,199}$/.test(slug)) redirect("/");
  const path = `/products/${slug}`;
  const r = await asShopper(`/storefront/products/${slug}/review`, { method: "PUT", body: { rating: Number(text(fd, "rating")), title: text(fd, "title"), body: String(fd.get("body") ?? "") } });
  if (!r.ok && r.status === 401) redirect(`/account/login?next=${encodeURIComponent(path)}`);
  if (!r.ok) redirect(`${path}?review_error=${encodeURIComponent(r.message)}#reviews`);
  redirect(`${path}?review_saved=1#reviews`);
}

export async function removeReview(fd: FormData): Promise<void> {
  const slug = text(fd, "slug");
  if (!/^[a-z0-9][a-z0-9-]{0,199}$/.test(slug)) redirect("/");
  await asShopper(`/storefront/products/${slug}/review`, { method: "DELETE" });
  redirect(`/products/${slug}#reviews`);
}

export async function redeemPoints(fd: FormData): Promise<void> {
  const r = await asShopper("/storefront/loyalty/redeem", { method: "POST", body: { points: text(fd, "points") } });
  if (!r.ok) back("/account/rewards", r.message);
  else redirect("/account/rewards?saved=1");
}
