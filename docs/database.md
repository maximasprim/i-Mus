# Database design

Shared PostgreSQL schema, `tenant_id` on every tenant-owned table. UTC timestamps. UUID primary keys. Money as integer minor units + currency.

## Implemented in migration 0001 (foundation slice)

| Table | Purpose | Key constraints |
|---|---|---|
| `users` | Platform identities (staff, owners, platform staff) | unique lower(email) |
| `tenants` | One row per business | unique `slug`; `status` check |
| `tenant_domains` | Custom domains + verification | unique `domain`; `verified_at`; unique verification token |
| `memberships` | user ↔ tenant with a `role_key` | unique `(tenant_id, user_id)` |
| `categories` | Tenant category tree | unique `(tenant_id, slug)`; composite parent FK `(tenant_id, parent_id)` |
| `attribute_definitions` | Configurable attributes | unique `(tenant_id, code)`; `data_type`, `options`, `is_required`, `is_filterable`, `unit` |
| `category_attributes` | Attribute groups per category | composite FKs to both |
| `products` | Core product | unique `(tenant_id, slug)`; `price_minor` int; `currency` |
| `product_attribute_values` | Typed values per product | composite FKs; value columns `value_text/number/bool/date` |
| `audit_events` | Append-only audit trail | indexed `(tenant_id, created_at)` |

Roles are code-defined for now (`iam/permissions.py`); platform staff are users with `users.platform_role` set. Database-stored custom roles come with the control-plane phase.

## Added in migration 0002

| Table | Purpose | Key constraints |
|---|---|---|
| `plans` | Plan definitions: prices (minor units), trial days, `limits` and `features` JSON | unique `code` |
| `subscriptions` | A tenant's plan and status | unique `tenant_id`; status check (`trialing`, `active`, `past_due`, `cancelled`) |

## Added in migration 0003

| Change | Purpose |
|---|---|
| `tenants.settings` (JSON) | Contact email/phone, county, town, tax rate in basis points |
| `tenants.published_at` | NULL until the owner publishes; public storefront 404s while NULL |
| `tenant_onboarding` | Per-tenant resume pointer (`current_step`) |

The remaining domains in the spec (inventory, orders, payments, billing, vendors, AI, notifications, webhooks) are scheduled in `docs/plan.md`; each lands with its own migration.

## Custom attributes without schema changes

`attribute_definitions` describes a field (code, label, type, options, unit, required, filterable). `product_attribute_values` stores one typed value per (product, attribute). Agriculture, footwear and electronics tenants differ only in rows, never in columns.

## ERD (foundation slice)

```mermaid
erDiagram
  users ||--o{ memberships : has
  tenants ||--o{ memberships : has
  roles ||--o{ memberships : grants
  tenants ||--o{ tenant_domains : owns
  tenants ||--o{ categories : owns
  tenants ||--o{ attribute_definitions : owns
  categories ||--o{ category_attributes : groups
  attribute_definitions ||--o{ category_attributes : in
  tenants ||--o{ products : owns
  categories ||--o{ products : classifies
  products ||--o{ product_attribute_values : has
  attribute_definitions ||--o{ product_attribute_values : defines
  tenants ||--o{ audit_events : logs
```

## Migration 0004: inventory and orders

All eight tables are tenant-scoped (composite FKs on `(tenant_id, id)`) and get RLS on Postgres.

| Table | Purpose |
|---|---|
| `warehouses` | Stock locations; one default per tenant; name unique per tenant |
| `inventory_balances` | `on_hand` and `reserved` per product and warehouse. CHECK: both >= 0 and `reserved <= on_hand`, the database-level oversell backstop |
| `stock_movements` | Append-only ledger of adjustments and sales |
| `order_counters` | Per-tenant order number sequence |
| `orders` | Status (CHECK against the 14 states), money in minor units (CHECK >= 0), `delivery` JSON, `tracking_token_hash` (SHA-256; the token is shown once) |
| `order_items` | Snapshot of product name, sku and price at purchase |
| `order_events` | Append-only status history |
| `stock_reservations` | Units held per order line: `reserved`, `released` or `consumed` |

`products.track_inventory` (default false) switches stock enforcement on for a product; the first stock adjustment sets it.

## Migration 0005: payments

`payment_attempts`: one row per STK Push (tenant-scoped, RLS on Postgres, composite FK to the order). `checkout_request_id` and `mpesa_receipt` are unique, so a replayed callback or a reused receipt cannot be applied twice. A partial unique index allows only one `pending` attempt per order. Status is one of `pending`, `succeeded`, `failed`, `needs_review`. The raw callback body is deliberately not stored yet; decide retention with legal before adding it.

## Retention (proposed, needs legal confirmation)

- Financial records and ledger: retained per Kenyan tax/record-keeping requirements; never hard-deleted.
- Audit events: append-only, retention configurable per platform setting.
- Customer personal data: erasure workflow anonymizes the profile but keeps order/financial rows.

## Migration 0006: refunds and ledger

| Table | Purpose |
|---|---|
| `refunds` | A refund the shop already sent by M-Pesa. `(tenant_id, mpesa_reference)` is unique; amount > 0. |
| `ledger_entries` | Append-only money record: `sale` rows are positive, `refund` rows negative (CHECK). `(tenant_id, kind, reference)` unique. A trigger rejects UPDATE and DELETE; corrections are new rows. Both tables are tenant-scoped with RLS on Postgres. |

## Migration 0007: account safety

`users.token_version` (ends sessions when bumped) and `users.email_verified_at`; `auth_tokens` (hash only, purpose, expiry, used_at); `email_outbox` (queued/sent/failed with retry schedule). None of these are tenant-scoped.

## Migration 0008: product photos

`product_images` (tenant-scoped, composite FK to products with cascade delete, RLS on Postgres): content type detected from the bytes, `data` bytea, alt text, position. Capped at 3 MB and 8 per product by the API.

## Migration 0009: approval and billing

`tenants.approved_at` (existing rows backfilled to `created_at`); `invoices` (status open/pending/review/paid/void, one unfinished invoice per tenant via partial unique index, unique checkout id and receipt); `subscription_reminders` (unique per tenant, due date and offset so each reminder is sent once).

## Migration 0010: shipping zones

`shipping_zones` (tenant-scoped, RLS on Postgres): name unique per shop, `counties` JSON list of canonical county names, fee, optional free-over threshold, delivery days range, position, active flag. Orders copy the zone name, county and delivery days into their own `delivery` JSON, so later zone edits never change past orders.

## Migration 0011: product variants

`product_variants` (tenant-scoped, RLS on Postgres): options JSON, normalised `combo_key` unique per product, optional SKU and price, active flag; composite unique `(tenant_id, product_id, id)` so other tables can prove a variant belongs to the same product. `inventory_balances`, `stock_movements`, `stock_reservations` and `order_items` gain nullable `variant_id` (composite FK with product); order items also snapshot `variant_label`. The balance uniqueness is now two partial unique indexes: one row per product/warehouse for plain products, one per variant/warehouse for variants. The CHECK constraints against overselling are unchanged and apply per row.

## Migration 0012: customers

`customers` (tenant-scoped, RLS on Postgres): unique `(tenant_id, phone)`, name, email, private notes, tags JSON, `marketing_opt_in` (default false). `orders.customer_id` (nullable, composite FK) links each order; existing orders are backfilled one customer per shop and phone. Totals are never stored on the customer.

## Migration 0013: storefront themes

`storefront_themes`: one row per shop (primary key `tenant_id`), `theme` JSON validated by the API against a fixed schema, RLS on Postgres.

## Migration 0014: promotions

`promotions` (tenant-scoped, RLS on Postgres): unique code per shop, kind percent/fixed, `value` (basis points or minor units), limits, window, `times_used` guarded by a CHECK against `max_uses`. `promotion_redemptions`: one row per order (unique), phone for the per-customer limit, status applied/released. `orders.discount_minor` (CHECK between 0 and the subtotal) and `orders.promotion_code` (snapshot).

## Migration 0015: suppliers and purchase orders

`suppliers` (unique name per shop), `purchase_order_counters`, `purchase_orders` (status CHECK, composite FKs to supplier and warehouse, unique number per shop) and `purchase_order_lines` (composite FKs to product and variant, `received` CHECKed between 0 and `quantity`). All tenant-scoped with RLS on Postgres. Receiving writes `stock_movements` rows through the same function as manual adjustments.

## Migration 0016: AI usage

`ai_usage` (tenant-scoped, RLS on Postgres): feature, model, input/output tokens, estimated cost in USD millionths, status ok/invalid/error, timestamp. Counts and cost only; prompts and replies are never stored, so no personal data is retained here.

## storefront_settings (0017)
One row per shop: `shopper_assistant` boolean (default false). Row-level security by tenant, like the other shop tables.

## support_articles, support_requests (0018)
`support_articles`: shop-approved text (title, body, published). `support_requests`: a shopper's hand-over (name, contact, message, reason, status open/resolved). Both have row-level security by tenant. `storefront_settings.support_assistant` (default false) switches the help box on.

## risk_reviews (0019)
One row per reviewed flag: `subject_key` (rule plus a hash of the subject, never a phone number), `status` (watching, dismissed, confirmed), `note`, `count` at review time, reviewer and time. Unique per shop and subject. Row-level security by tenant.

## Migration 0020: platform read
`platform_read` policy on `products` (SELECT only, active when `app.platform_read = 'on'` for the transaction). Used by platform-admin routes for cross-shop counts. Writes still require the shop scope.

## copilot_actions (0021)
One row per proposed change: tenant, proposer, action, validated args, preview, status (proposed/executed/cancelled), result, expiry (15 minutes), decided time. Row-level security like the other shop tables.

## vendors, products.vendor_id (0022)
`vendors`: shop-scoped seller records (status applied/approved/rejected/suspended, commission in basis points 0-5000, decision note and decider), unique (tenant, id) and (tenant, slug), row-level security. `products.vendor_id` is nullable (null = the shop's own product) with a composite foreign key to vendors added on Postgres by the migration.

## site_content, sales_inquiries (0023)
Platform-wide tables (no shop scope, no row-level security). `site_content`: one row per edited public page (key, JSON data, editor, time); a missing row means built-in text. `sales_inquiries`: contact-form messages with status new/handled.

## products SEO columns (0024)
`seo_title`, `seo_description`, `tags` (JSON), `keywords` (JSON); all nullable or empty by default. Added with inspector guards because 0001 builds from current models.

## users MFA columns (0025)
`totp_secret` (plain text for now), `totp_enabled_at`, `totp_last_counter` (blocks replay of a used code), `recovery_hashes` (hashed one-time codes). Guarded like 0024.

## shop_pages (0026)
Primary key (tenant, key); key is one of about, shipping, returns, privacy, terms, contact. JSON `data` holds the validated page. Row-level security by tenant. A missing row means the page is not published.

## users.totp_secret widened (0027)
String(255) so an encrypted value fits (`enc1:` plus a Fernet token). Postgres only; SQLite ignores length.

## vendor_payouts (0028)
One row per payout: tenant, vendor (composite FK), period start and end (whole Kenya days), sales, refunds, commission rate and amount, net owed (must be positive), status pending/paid/cancelled, payment reference, who created and paid, times. Row-level security by tenant. The application refuses overlapping periods for the same seller unless the earlier payout was cancelled.

## vendors.user_id (0029)
Nullable link from a seller to their login. The login's membership has role `vendor`. Guarded column add.

## disputes (0030)
One row per shopper report: tenant, order (composite FK), optional product and seller, reason, message, status (open, seller_replied, resolved_refund, resolved_no_action), the seller's single reply, the shop's decision note, who decided and when. Row-level security by tenant.

## shop_logos (0031)
One row per shop (tenant is the primary key): content type and image bytes. Row-level security by tenant. Public read is by shop host only.

## order_parts (0032)
One row per (order, seller): snapshot of that seller's lines, units and sales total, fulfilment status (new, accepted, rejected, packed, shipped, delivered), a note, change time. Unique per order and seller; composite foreign keys to orders and vendors; row-level security by tenant.

## vendor_documents (0033)
Seller verification files: kind, cleaned file name, detected content type, bytes, review status (pending, accepted, rejected), reviewer note, reviewer and time. Cascades with the seller. Row-level security by tenant. Personal data: the retention period is a decision for you and your lawyer.

## storefront_layouts, shop_images (0034)
`storefront_layouts`: one row per tenant holding the validated homepage layout as JSON (hero, sections, menu, footer links, search title and description). `shop_images`: one row per tenant and kind (favicon, social, hero) with detected content type and bytes. Both have row-level security by tenant.

## import_jobs (0035)
Large product CSV imports: status (queued, running, done, failed), the file text (cleared when the job ends), counts (rows, created, skipped, with problems), up to 200 row errors, a message, times. Row-level security by tenant.

## refresh_tokens (0036)
One row per refresh token: user, family (one sign-in), hash only (never the token), the user's session version at issue, expiry, used and revoked times. No tenant column: it belongs to the person, not a shop. Purged a week after expiry.

## payout_disbursements (0039)
One M-Pesa B2C attempt for a seller payout: payout_id, originator_id (unique), phone, amount_minor, status (initiated, accepted, succeeded, failed, unknown, needs_review), result and receipt. Partial unique index allows one live attempt per payout. Row level security by tenant.
