# Deployment guide (single server, managed Postgres)

This is the path from a fresh server to a live platform. Nothing here has been run against real providers from this repository's build environment, so treat the smoke tests at the end as the proof. For day-to-day running, see `operations.md`. For the table layout, see `erd.md`.

## 1. What runs where

| Piece | Where | Notes |
|---|---|---|
| Postgres | Managed (for example Supabase) | Not in the compose file. Backups are the provider's job; see section 9. |
| Redis | `redis` container | Rate-limit counters only. Losing it on restart is harmless. |
| API | `api` container (port 8000, private) | FastAPI. M-Pesa callbacks reach it through `api.<platform domain>`. |
| Worker | `worker` container, **exactly one** | `python -m app.worker`: abandoned-order release, reminders, retention, payouts, notifications. |
| Web | `web` container (port 3000, private) | Next.js, built with `npm run build`, served with `npm run start`. |
| Caddy | `caddy` container (ports 80 and 443) | HTTPS certificates, issued on demand only for hosts the API approves. |

## 2. Before you start

1. A server with Docker and the compose plugin, ports 80 and 443 open to the internet.
2. A domain you control, the **platform domain** (for example `example.com`).
3. DNS records at your registrar, all pointing to the server's IP:
   - `example.com` and `www.example.com` (marketing site)
   - `api.example.com` (API and M-Pesa callbacks)
   - `*.example.com` (wildcard: every shop is `<slug>.example.com`, and the back-office lives on the same host family)
4. Shops with their own domain: the owner adds a CNAME or A record to your server and verifies the domain in the dashboard. Caddy fetches the certificate the first time someone visits, once the API says the domain is verified and the shop is active.

## 3. Database (Supabase or any Postgres 15+)

1. Create the project. Use the **direct** connection string or the session pooler. The API uses row-level security with transaction-local settings, which does **not** work through a transaction-mode pooler (PgBouncer in transaction mode). If you must pool, use session mode.
2. The app must connect as a **non-superuser** role that does not have `BYPASSRLS`. Superusers and the table owner skip row-level security, which would silently turn tenant isolation off. Run the migrations as the owner, then connect the API as a separate role:
   ```sql
   create role app_user login password '<long random>' nosuperuser nobypassrls;
   grant usage on schema public to app_user;
   grant select, insert, update, delete on all tables in schema public to app_user;
   grant usage, select on all sequences in schema public to app_user;
   alter default privileges in schema public grant select, insert, update, delete on tables to app_user;
   alter default privileges in schema public grant usage, select on sequences to app_user;
   ```
   Migrations use `DATABASE_URL` too, so either run them once with the owner's URL (`alembic upgrade head` from your machine), or give `app_user` its own migration step with the owner URL. The compose file's `migrate` job uses whatever is in `apps/api/.env`; if that is `app_user`, run migrations separately with the owner URL first.
3. Format: `DATABASE_URL=postgresql+psycopg://app_user:<password>@<host>:5432/postgres?sslmode=require` (match the driver your `requirements.txt` installs).
4. After the first migration, run the RLS check described in `operations.md` (the Postgres tests in `tests/test_rls_postgres.py`) against an empty scratch database, not production.

## 4. Configuration

Copy `apps/api/.env.example` to `apps/api/.env`, and create `infra/.env` with the three values compose itself needs:

```
PLATFORM_DOMAIN=example.com
ACME_EMAIL=you@example.com
TLS_ASK_SECRET=<same value as in apps/api/.env>
```

In production the API refuses to start with weak or missing values (for example short secrets, `AI_PROVIDER=mock`, or a selected provider without its keys). Generate secrets with `openssl rand -hex 32`.

| Variable | Required | Meaning |
|---|---|---|
| `ENVIRONMENT` | yes | `production` |
| `DATABASE_URL` | yes | See section 3. |
| `JWT_SECRET` | yes | 32+ characters. Changing it signs everyone out. |
| `SECRETS_KEY` | yes | 32+ characters. Encrypts stored authenticator keys. **Do not lose or change it** or enrolled users cannot sign in with their authenticator. |
| `PLATFORM_DOMAIN` | yes | `example.com`. Also a build argument for the web image. |
| `WEB_BASE_URL` | yes | `https://example.com`. Used in email links. |
| `CORS_ORIGINS` | yes | Comma-separated origins allowed to call the API from a browser, usually `https://example.com`. |
| `REDIS_URL` | recommended | `redis://redis:6379/0` |
| `TRUSTED_PROXY_HOPS` | yes behind Caddy | `1`. Without it every visitor looks like the proxy's address and rate limits and fraud checks are wrong. |
| `TLS_ASK_SECRET` | yes for custom domains | Long random string. Empty switches the certificate-approval endpoint off, so Caddy will refuse every on-demand certificate. |
| `MPESA_ENV` | yes | `sandbox` until go-live, then `production`. |
| `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, `MPESA_SHORTCODE`, `MPESA_PASSKEY` | yes | From the Daraja portal. |
| `MPESA_CALLBACK_BASE_URL` | yes | `https://api.example.com` (must be public https). |
| `MPESA_CALLBACK_SECRET` | yes | Master secret; each shop's callback URL carries a secret derived from it. |
| `MPESA_CALLBACK_ALLOWED_IPS` | optional | Safaricom's published callback source addresses, if you want to restrict by IP. |
| `MPESA_B2C_ENABLED`, `MPESA_B2C_SHORTCODE`, `MPESA_INITIATOR_NAME`, `MPESA_SECURITY_CREDENTIAL` | only for seller payouts | Leave off until you have decided where shop money sits (see `marketplace.md`). |
| `B2C_MAX_PAYOUT_MINOR`, `B2C_DAILY_CAP_MINOR` | optional | Payout limits, in cents (minor units). |
| `EMAIL_PROVIDER` | yes | `resend` or `smtp` (not `console`). |
| `RESEND_API_KEY` | if resend | |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | if smtp | |
| `EMAIL_FROM` | yes | A sender on a domain you have verified (section 7). |
| `SALES_NOTIFY_EMAIL` | optional | Gets a note when the website contact form is used. |
| `OPS_ALERT_EMAIL` | strongly recommended | Gets an email (at most hourly) when the worker errors or payments need review. |
| `SMS_PROVIDER` | optional | `africastalking`; `console` only prints. |
| `AT_USERNAME`, `AT_API_KEY`, `AT_SENDER_ID` | if SMS | |
| `AI_PROVIDER` | optional | `none` or `openai_compatible`. |
| `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, `AI_VISION` | if AI | |
| `AI_TIMEOUT_SECONDS`, `AI_MAX_OUTPUT_TOKENS`, `AI_DEFAULT_MONTHLY_REQUESTS`, `AI_PRICE_*` | optional | Limits and cost estimates. |
| `REQUIRE_STAFF_MFA` | optional | Defaults to on in production. |
| `REQUIRE_TENANT_APPROVAL` | optional | If true, shops need platform approval before publishing. |
| `UNPAID_ORDER_HOLD_MINUTES`, `WORKER_INTERVAL_SECONDS`, `VENDOR_DOCUMENT_RETENTION_DAYS` | optional | Tuning. |

Web (`apps/web`): `API_URL` (set by compose to `http://api:8000`) and `NEXT_PUBLIC_PLATFORM_DOMAIN`, which is **baked in at build time**: changing the domain means rebuilding the web image.

## 5. Build and start

```
cd infra
docker compose -f docker-compose.prod.yml build
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml logs -f migrate api
```

The `migrate` job runs `alembic upgrade head` (through migration 0047 at the time of writing) before the API and worker start. If it fails, the API will not start; read its log.

## 6. First admin and starter data

```
docker compose -f docker-compose.prod.yml run --rm -e SUPERADMIN_PASSWORD='<long password>' api \
  python -m app.scripts.create_superadmin you@example.com "Your Name"
```

Sign in at the back-office, turn on authenticator sign-in (required for platform staff in production), then open **Admin > Settings** to check the maintenance switch, announcement, sign-ups and currencies. Do not run `seed_demo` in production.

## 7. Email deliverability

Verify your sending domain at the email provider and add the SPF and DKIM records it gives you (and a DMARC record, starting with `p=none`). Without these, receipts and password resets land in spam. Send a test from **Admin** and read the headers.

## 8. M-Pesa go-live (Daraja)

1. Test everything on `MPESA_ENV=sandbox` first (STK push, success, cancel, timeout).
2. Complete Safaricom's go-live for your paybill or till. Get production consumer key and secret, shortcode and passkey.
3. Set `MPESA_ENV=production` and the production values, then restart `api`, `worker`.
4. Make one real small payment, then confirm: the order is marked paid, the receipt arrives, and the payment appears in the ledger and reconciliation report.
5. Callbacks must reach `https://api.<domain>/...` over public https. If payments stay "pending", check the API log and that port 443 is open.

## 9. Backups and recovery

- Enable the database provider's daily backups and, if offered, point-in-time recovery. Do a restore into a scratch project once, before launch, and write down how long it took.
- Uploaded files: if you store them outside Postgres, back that location up too (see `operations.md`).
- Keep `SECRETS_KEY` and `JWT_SECRET` in a password manager, separate from the server.

## 10. Smoke tests after every deploy

1. `curl https://api.<domain>/health/ready` returns 200.
2. The marketing site loads over https; `https://<domain>` shows no certificate warning.
3. Create a test shop, publish it, open `https://<slug>.<domain>` (first load may take a few seconds while a certificate is issued).
4. Place an order and pay with M-Pesa (sandbox or a small real amount); confirm it is paid and the email arrives.
5. As the owner, open the dashboard order and the reports pages; as a different shop's owner, confirm you cannot see it.
6. Add a custom domain to a shop, verify it, visit it, and confirm a certificate is issued. Visit a random unknown host and confirm **no** certificate is issued for it (Caddy's log shows the ask being refused).
7. `docker compose logs worker` shows a cycle every minute with no errors.

## 11. Monitoring

- Alerts: set `OPS_ALERT_EMAIL`. Also point an external uptime monitor at `/health/ready` and at one shop page.
- Logs: `docker compose logs` (each API error carries a request id shown in the error body, so a customer's report can be traced).
- Platform health: **Admin > Analytics** and the payments-needing-review list.

## 12. Updating and rolling back

Update: pull the new code, `build`, `up -d`. Migrations run first.

Rollback of code: redeploy the previous version. Migrations are forward-only in practice; most are additive, so older code usually still works, but check each new migration's `downgrade` before relying on it and take a database backup before any release that includes a migration.

## 13. Hardening checklist

- [ ] Database role is not a superuser and has no `BYPASSRLS` (section 3).
- [ ] `TRUSTED_PROXY_HOPS=1`, `TLS_ASK_SECRET` set.
- [ ] Only ports 80 and 443 exposed; database firewall allows only the server.
- [ ] Server updates and Docker image updates scheduled.
- [ ] Platform staff all use authenticator sign-in.
- [ ] `OPS_ALERT_EMAIL` and an external uptime check are set.
- [ ] A restore from backup has been tested.
- [ ] Legal pages have been reviewed by a lawyer.
- [ ] Swahili text has been reviewed by a native speaker.

## 14. Applying the delivered zips

Unzip each over the project in this order, then run `bash verify.sh` after each, or once at the end: search, accounts, reviews, details, UI, webhooks, shipments, reports, controls, unpaid, loyalty, privacy, pwa, deployment. Migrations 0044 to 0047 arrive with shipments, controls, unpaid and loyalty.
