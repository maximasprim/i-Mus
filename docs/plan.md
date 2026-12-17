# Implementation plan

Each phase ends with working vertical slices, tests and updated docs.

| Phase | Scope | Status |
|---|---|---|
| 1. Foundation | Repo, API skeleton, auth, tenant resolution, RBAC, migrations, audit, CI, Docker Compose, isolation tests, web shell with host-based tenant resolution | **This pass** |
| 1b. Catalog slice | Categories, attribute engine, products + attribute values end to end (API done here; UI next) | API done, UI next |
| 2. Control plane | Plans, entitlements, onboarding and superadmin APIs plus their first screens written; still to do: tenant approval flow, staff-created tenants, trial expiry | Mostly written (untested) |
| 3. Commerce core | Variants, inventory/warehouses/reservations, storefront themes + builder, cart, checkout, orders state machine, customers, shipping zones | In progress: inventory, checkout, order lifecycle, cart, staff screens, variants, shipping zones and customers and a safe theme editor written (untested). Missing: a drag-and-drop page builder and logo/banner uploads (deferred) |
| 4. Payments & billing | Daraja sandbox STK Push, callbacks, status verification, ledger, subscription invoices, reconciliation | In progress: M-Pesa STK Push and callback written (untested, fake client only). Reconciliation worker written. Missing: refunds, ledger, subscription invoices |
| 5. Business modules | Suppliers/POs, promotions, analytics, marketplace, notifications outbox | In progress: notifications outbox, discount codes and sales/stock reports and suppliers/purchase orders written (untested). Missing: marketplace |
| 6. AI | Provider abstraction, copilot (tool-based, no raw SQL), listing assistant, shopper assistant, forecasting, metering | In progress: provider abstraction, quota, metering, validation and the listing assistant and read-only copilot and shopper assistant and statistical demand forecast and draft-only marketing assistant and grounded customer support and rule-based risk flags and a rule-based platform operations summary and photo checks with optional vision suggestions written (untested, never run against a real provider). Missing: copilot write actions with confirmation |
| 7. Hardening | Full test pyramid, E2E, performance/a11y, monitoring, backups, staging | Planned |

## Next slice after this pass

0. Run both test suites and `npm run typecheck` on a networked machine and fix what they find (nothing has been executed yet).

1. Product editing and photo upload (Supabase Storage), category/attribute editing.
2. Tenant approval flow (new stores wait for review), trial expiry, staff-created tenants.
3. A real marketing site with pricing from `/plans`.
4. Phase 3: variants and inventory, then cart and checkout.

## State at checkpoint 27
Every spec area has a first version except the items under "Not started" in docs/status.md. Nothing has been run against real Postgres, Redis, Daraja or an AI provider. Next: run `bash verify.sh` with internet, fix failures, then decide the marketplace payment arrangement. Operations checklist: docs/operations.md.
