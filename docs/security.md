# Security model

## Principles

- The backend is the sole trusted authority. The browser holds no service-role key, DB credential, AI key or Daraja secret.
- Never trust client-supplied tenant IDs, roles, prices, totals or payment status.
- Least privilege: explicit permission strings checked per route.

## Authentication

- Passwords hashed with bcrypt (cost configurable). Minimum length enforced.
- Short-lived access JWTs (default 30 min) with `sub`, `iat`, `exp`, `typ`. Secret from env, required in production.
- Refresh tokens with rotation and reuse detection are built (see status.md). Platform staff MFA is enforced in production (`REQUIRE_STAFF_MFA`). Phone number confirmation by SMS is built.

## Authorization

- Tenant routes: `/tenants/{tenant_id}/...` → `require_permission("catalog:write")` loads the caller's membership for that tenant and checks the role's permissions. No membership → `404` (not `403`) so tenant existence is not leaked.
- Platform routes: `/admin/...` require a platform role.
- Roles/permissions are data (tables), seeded with the suggested tenant roles.

## Tenant isolation layers

See `architecture.md`. Summary: authz dependency → scoped queries → composite FKs → RLS → namespaced storage/cache/queue → automated tests.

### RLS plan

```sql
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE products FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON products
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid);
```

The API sets `SET LOCAL app.tenant_id = '<verified id>'` inside each transaction after authorization, using a role without `BYPASSRLS`. Migration `0001` applies policies when running on PostgreSQL and skips them on SQLite (tests).

## Transport and headers

Security headers middleware (nosniff, frame deny, referrer policy), strict CORS allowlist from env, request IDs on every response, no secrets or tokens in logs.

## Payments (planned, Phase 4)

Idempotency keys, callback verification via transaction-status query, replay protection, append-only ledger. No order is marked paid from a frontend signal or an unverified callback.

## Items needing professional confirmation

- Kenya Data Protection Act, 2019: registration with the ODPC, lawful basis, cross-border transfer (Supabase/AI providers), retention periods.
- Holding or distributing marketplace seller funds (CBK payment service provider rules).
- KRA tax/e-invoicing obligations for tenants and for the platform's own subscription fees.
