import { expect, test, type Page } from "@playwright/test";
import { API, makeShop, PASSWORD, shopUrl, WEB_PORT, type Shop } from "./helpers";

const main = (path: string) => `http://localhost:${WEB_PORT}${path}`;

async function signIn(page: Page, shop: Shop) {
  await page.goto(main("/login"));
  await page.locator("#email").fill(shop.email);
  await page.locator("#password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function twoTextSections(request: Parameters<typeof makeShop>[0], shop: Shop) {
  const put = await request.put(`${API}/tenants/${shop.tenantId}/storefront/layout`, {
    headers: { Authorization: `Bearer ${shop.token}` },
    data: { hero: null, nav: [], footer_links: [], seo_title: "", seo_description: "", sections: [{ type: "text", heading: "First block", body: "one" }, { type: "text", heading: "Second block", body: "two" }] },
  });
  expect(put.ok(), await put.text()).toBeTruthy();
}

test("the owner can move a homepage section down and the shop follows", async ({ page, request }) => {
  const shop = await makeShop(request);
  await twoTextSections(request, shop);
  await signIn(page, shop);
  await page.goto(main(`/dashboard/${shop.tenantId}/homepage`));
  await page.getByRole("button", { name: "Move section 1 down" }).click();
  await page.getByRole("button", { name: "Save homepage" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();

  await page.goto(shopUrl(shop.slug));
  const headings = await page.getByRole("heading", { level: 2 }).allTextContents();
  expect(headings.indexOf("Second block")).toBeGreaterThanOrEqual(0);
  expect(headings.indexOf("Second block")).toBeLessThan(headings.indexOf("First block"));
});

test("the homepage preview follows what the owner types", async ({ page, request }) => {
  const shop = await makeShop(request);
  await signIn(page, shop);
  await page.goto(main(`/dashboard/${shop.tenantId}/homepage`));
  await page.locator("#hero_headline").fill("Welcome to the farm");
  const preview = page.getByRole("complementary", { name: "Live preview" });
  await expect(preview).toContainText("Welcome to the farm");
});

test("the language switch changes the main site and keeps the visitor on the same page", async ({ page }) => {
  await page.goto(main("/lang?to=sw&next=/pricing"));
  await expect(page).toHaveURL(/\/pricing$/);
  await expect(page.getByRole("heading", { name: "Bei rahisi" })).toBeVisible();
  await page.goto(main("/lang?to=en&next=/pricing"));
  await expect(page.getByRole("heading", { name: "Simple pricing" })).toBeVisible();
});

test("the language switch never sends a visitor to another website", async ({ request }) => {
  for (const next of ["https://evil.example/", "//evil.example/", "/\\evil.example"]) {
    const res = await request.get(main(`/lang?to=sw&next=${encodeURIComponent(next)}`), { maxRedirects: 0 });
    const loc = res.headers()["location"] ?? "";
    expect(loc.startsWith("/") && !loc.startsWith("//") && !loc.includes("evil")).toBeTruthy();
  }
});

test("a shopper can read the shop in Swahili and the choice sticks on the shop's own address", async ({ page, request }) => {
  const shop = await makeShop(request);
  await page.goto(shopUrl(shop.slug, "/lang?to=sw&next=/cart"));
  await expect(page).toHaveURL(new RegExp(`${shop.slug}\\.localhost.*/cart$`));
  await expect(page.getByRole("heading", { name: "Kikapu chako" })).toBeVisible();
  await expect(page.getByText("Kikapu chako ni tupu.")).toBeVisible();
  await page.goto(shopUrl(shop.slug));
  await expect(page.getByRole("button", { name: "Weka kikapuni" }).first()).toBeVisible();
});

test("the dashboard lists the shop's products", async ({ page, request }) => {
  const shop = await makeShop(request);
  await signIn(page, shop);
  await page.goto(main(`/dashboard/${shop.tenantId}/products`));
  await expect(page.getByText(shop.productName).first()).toBeVisible();
});
