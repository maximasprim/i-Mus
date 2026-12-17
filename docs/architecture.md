# Architecture

## Shape

A **modular monolith** with three deployables sharing one codebase and one database:

| App | Role | Host |
|---|---|---|
| `apps/web` | Next.js (App Router) — marketing site, storefronts, tenant back-office, superadmin | Vercel |
| `apps/api` | FastAPI — the only trusted authority for business rules, authz, payments, billing | Render |
| `apps/worker` | ARQ workers — reconciliation, notifications outbox, reports, AI jobs | Render |

Supabase provides Postgres, Storage and (optionally) Auth. Redis backs the queue, rate limits and short-lived caches.
No microservices. Domain modules inside `apps/api/app/modules/*` keep clean seams so hot paths (payments, search) can be extracted later.

```
Browser ──► Next.js (host header → tenant slug) ──► FastAPI /api/v1 ──► Postgres (Supabase)
                                                        │                   ▲
                                                        ├── Redis/ARQ ──► worker
                                                        └── Daraja, AI providers, SMS/email
```

## Backend module layout

```
apps/api/app/
  core/        config, db, security (JWT, hashing), errors, request-id middleware
  tenancy/     tenant resolution, tenant context, domain verification
  iam/         users, memberships, roles, permissions, auth routes
  catalog/     categories, attribute definitions/values, products   (next slice)
  inventory/   warehouses, balances, reservations, movements       (later)
  orders/      carts, checkout, order state machine                (later)
  payments/    provider interface, Daraja adapter, ledger          (later)
  billing/     plans, entitlements, subscriptions, invoices        (later)
  ai/          provider abstraction, tools, metering               (later)
  audit/       append-only audit events
```

Rules: routers → services → repositories. Routers never touch the ORM directly for writes. Every tenant-owned query goes through a tenant-scoped repository helper.

## Tenant resolution

Resolution order, performed **server-side** in `tenancy.resolver`:

1. `Host` header matches a verified row in `tenant_domains` (custom domain).
2. `Host` is `<slug>.<PLATFORM_DOMAIN>` and `<slug>` exists in `tenants`.
3. Explicit `X-Tenant-Slug` header — **only honoured for authenticated back-office calls** and then re-checked against the caller's membership.

The browser never supplies a trusted tenant ID. For authenticated staff, the tenant is taken from the URL path (`/tenants/{tenant_id}/...`), and `require_membership` verifies the JWT subject belongs to that tenant with the needed permission. A customer/anonymous storefront request gets its tenant only from step 1 or 2.

## Isolation, in layers

1. **Authorization dependency** on every tenant route (membership + permission).
2. **Scoped repositories**: all reads/writes add `tenant_id = :ctx.tenant_id`.
3. **Composite foreign keys** `(tenant_id, id)` so a child row can never reference another tenant's parent.
4. **Postgres RLS** as defense in depth, keyed on `current_setting('app.tenant_id')`, set per-transaction by the API (`SET LOCAL`). The API connects with a non-superuser role that does not bypass RLS. See `docs/security.md`.
5. **Namespaced** storage paths (`tenants/{tenant_id}/…`), cache keys, queue payloads and AI retrieval contexts.
6. **Automated tests** (`apps/api/tests/test_tenant_isolation.py`).

## Money

Integer minor units + ISO-4217 code. Never floats. Ledger entries are append-only; corrections are new compensating entries.

## Decisions and defaults

| Decision | Default | Why |
|---|---|---|
| Auth | Backend-issued JWT (argon2/bcrypt hashed passwords); Supabase Auth pluggable later | Keeps authz in one place; avoids two sources of truth for memberships |
| IDs | UUIDv4 | Simple, non-enumerable |
| Search | Postgres FTS + `pg_trgm` | Enough until scale demands more |
| Queue | ARQ (async, Redis) | Matches async FastAPI |
| Dev DB | SQLite for unit tests, Postgres in Docker Compose | Fast tests; RLS and composite-FK enforcement need Postgres tests (not yet written) |
| ORM style | Synchronous SQLAlchemy 2.x | Simpler transactions; FastAPI runs sync routes in a threadpool |
| Subscriptions via M-Pesa | Scheduled invoice + STK Push, tenant-initiated | Daraja has no card-style auto-recurring charge |
| Marketplace funds | Not held by the platform until an approved provider arrangement exists | Regulatory; flagged for professional confirmation |
