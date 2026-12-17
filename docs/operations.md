# Operations runbook

Written from the design, not from running production. Check each step on a staging copy before relying on it.

## What runs
- API (FastAPI) and web (Next.js) containers, a worker (`python -m app.worker`), Postgres (Supabase), Redis.
- `GET /health` says the process is up. `GET /health/ready` also checks the database. Point the load balancer at `/health/ready`.

## Running the tests without a local machine
Push the project to a GitHub repository (the `.github/workflows/ci.yml` file is included). Every push runs the pure tests, the full API suite, the Postgres row-level security tests against a real Postgres 16, the undefined-name scan, and the web typecheck and build. Open the repository's Actions tab; failed steps show their output, and the API test report is attached to the run. Send that output back to be fixed.

## Before the first real launch (staging checklist)
1. Run `bash verify.sh` on a machine with internet. Fix every failure first; the suites were written but never run.
2. Set `TEST_POSTGRES_URL` to a scratch database and run again so the row-level security tests execute.
3. Create a staging database, run `alembic upgrade head`, then `alembic downgrade -1` and `upgrade head` once to prove the latest migration reverses.
4. Use a database role that is not a superuser for the app (superusers bypass row-level security). The dev `infra/docker-compose.yml` already does: `infra/db/init-roles.sql` creates `app` as a non-superuser that owns the database. If you had a dev volume from before, run `docker compose down -v` once so the role is created.
5. Set secrets from the environment, never from files in the repo: JWT secret, `MPESA_*`, AI provider key, `TRUSTED_PROXY_HOPS` to match your proxy, `MPESA_CALLBACK_ALLOWED_IPS` once Safaricom's list is confirmed.
6. Run Daraja sandbox payments end to end, including a callback that never arrives (the worker's status check) and a duplicate callback.
7. Set `EMAIL_PROVIDER` (resend or smtp), `EMAIL_FROM` on a domain you have verified with the provider, `SALES_NOTIFY_EMAIL`, and `SECRETS_KEY` (back it up separately from the database). Send yourself a test order confirmation.
8. Have the terms, privacy and cookies pages reviewed by a lawyer.

## Backups and restore
- Turn on the database provider's daily backups and point-in-time recovery; confirm the retention period.
- Money lives in the append-only ledger. After any restore, compare ledger totals to the provider's statements before reopening checkout.
- Practice a restore into a new database every quarter and time it.

## Watching it
- Alert on: `/health/ready` failing, worker not running (set `OPS_ALERT_EMAIL` so it emails you about its own errors; it cannot tell you it has stopped entirely, so also watch that its log keeps moving), payment callbacks failing signature checks, a sudden rise in 401/429 on login.
- The Platform admin pages show shops, plan state and risk flags; check them daily at first.

## Incidents
- Payment problems: stop new checkouts by suspending the shop (status `suspended`), reconcile ledger against M-Pesa statements, then reopen.
- Suspected account takeover: reset the user's password (ends sessions) and have them turn on multi-factor sign-in.
- Rotate the JWT secret to end every session at once.

## Known gaps
No alerting wiring, Redis and Daraja paths unproven, large CSV imports run inside the request.
