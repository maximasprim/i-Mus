# End-to-end tests

Real browser (Playwright + Chromium) against the running API and web app. Shops are built through the API, then driven through the real storefront and dashboard. Run by CI (job `e2e`); to run locally:

```bash
# terminal 1: API (PLATFORM_DOMAIN=localhost, a Postgres or the default SQLite file)
cd apps/api && alembic upgrade head && uvicorn app.main:app --port 8000
# terminal 2: web
cd apps/web && npm install && API_URL=http://localhost:8000 NEXT_PUBLIC_PLATFORM_DOMAIN=localhost npm run build && npm start
# terminal 3
cd e2e && npm install && npx playwright install chromium && npm test
```

The tests use only addresses like `shop-name.localhost:3000`; nothing is sent to real services (email and SMS use the console providers, M-Pesa is not called).

## What is covered
`tests/shop.spec.ts`: shopper buys, unpublished shop 404, homepage layout shows, sign-in with silent renewal, sign-out. `tests/dashboard.spec.ts`: moving a homepage section, live preview, Swahili on the main site and on a shop's own address, the language link refusing other websites, dashboard product list. Not covered: paying (needs a Daraja sandbox or a signed callback with the callback secret), B2C payouts, staff invitations, AI features.

## Installable shop (manual check, needs https)
1. Open a shop on a phone in Chrome; DevTools > Application > Manifest should list the shop's name and three icons with no errors.
2. Install it from the browser menu; it should open without the browser bar, in the shop's colour.
3. Switch on airplane mode and reload: the "You are offline" page appears, in English and Swahili.
4. Back online, sign in as a shopper, go offline again: no account page or order is shown from the device.
