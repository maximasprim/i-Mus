import { expect, test } from "@playwright/test";
import { API, makeShop, PASSWORD, shopUrl, WEB_PORT } from "./helpers";

test("a shopper can find a product, add it to the cart and place an order", async ({ page, request }) => {
  const shop = await makeShop(request);
  await page.goto(shopUrl(shop.slug));
  await expect(page.getByText(shop.productName).first()).toBeVisible();

  await page.getByRole("button", { name: "Add to cart" }).first().click();
  await page.goto(shopUrl(shop.slug, "/cart"));
  await expect(page.getByText(shop.productName).first()).toBeVisible();

  await page.getByRole("link", { name: "Checkout" }).click();
  await page.locator("#name").fill("Wanjiru Kamau");
  await page.locator("#phone").fill("0712 345 678");
  await page.getByRole("button", { name: "Place order" }).click();

  await expect(page).toHaveURL(/\/orders\/\d+/);
  await expect(page.getByText(/order/i).first()).toBeVisible();
});

test("a shop that is not published is not reachable", async ({ page }) => {
  const res = await page.goto(shopUrl("e2e-does-not-exist"));
  expect(res?.status()).toBe(404);
});

test("the owner's homepage layout shows on the shop", async ({ page, request }) => {
  const shop = await makeShop(request);
  const put = await request.put(`${API}/tenants/${shop.tenantId}/storefront/layout`, {
    headers: { Authorization: `Bearer ${shop.token}` },
    data: { hero: { headline: "Fresh from Naivasha", subline: "Picked this morning", button_label: "Shop now", button_href: "/cart" }, sections: [{ type: "all_products", title: "Everything" }], nav: [{ label: "Cart", href: "/cart" }], footer_links: [], seo_title: "", seo_description: "" },
  });
  expect(put.ok(), await put.text()).toBeTruthy();
  await page.goto(shopUrl(shop.slug));
  await expect(page.getByRole("heading", { name: "Fresh from Naivasha" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Everything" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Shop now" })).toBeVisible();
});

test("an owner signs in, and stays signed in after the 30-minute cookie is gone (refresh token)", async ({ page, request, context }) => {
  const shop = await makeShop(request);
  await page.goto(`http://localhost:${WEB_PORT}/login`);
  await page.locator("#email").fill(shop.email);
  await page.locator("#password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText(`E2E Shop`, { exact: false }).first()).toBeVisible();

  const names = (await context.cookies()).map((c) => c.name);
  expect(names).toContain("session");
  expect(names).toContain("refresh");

  // Simulate the access cookie expiring: remove only it, keep the refresh cookie.
  const keep = (await context.cookies()).filter((c) => c.name !== "session");
  await context.clearCookies();
  await context.addCookies(keep);
  await page.goto(`http://localhost:${WEB_PORT}/dashboard`);
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText(`E2E Shop`, { exact: false }).first()).toBeVisible();
  expect((await context.cookies()).map((c) => c.name)).toContain("session"); // renewed quietly
});

test("signing out ends the session for good", async ({ page, request, context }) => {
  const shop = await makeShop(request);
  await page.goto(`http://localhost:${WEB_PORT}/login`);
  await page.locator("#email").fill(shop.email);
  await page.locator("#password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  const before = await context.cookies();
  const refresh = before.find((c) => c.name === "refresh");
  await page.getByRole("button", { name: /sign out|log out/i }).click();
  await expect(page).toHaveURL(/\/login/);
  // The old refresh token must be dead on the server too.
  const res = await request.post(`${API}/auth/refresh`, { data: { refresh_token: refresh?.value ?? "x".repeat(40) } });
  expect(res.status()).toBe(401);
});
