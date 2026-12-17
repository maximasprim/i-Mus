# Commerce SaaS

Multi-tenant e-commerce platform: Next.js + FastAPI + Supabase Postgres. See `docs/` for architecture, schema, security and plan, and `docs/status.md` for exactly what exists and what has been verified. Diagram: `docs/erd.md`. Going live: `docs/deployment.md`.

## Run the API locally

```bash
cd apps/api
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
pytest                      # run the tests first
uvicorn app.main:app --reload   # docs at http://localhost:8000/api/v1/docs
```

Load three demo stores (agriculture, footwear, electronics; same tables, different attributes):

```bash
DEMO_PASSWORD='a-long-password' python -m app.scripts.seed_demo
# logins: owner@farm-demo.example, owner@shoes-demo.example, owner@tech-demo.example
# storefronts: http://farm-demo.localhost:3000 and so on (set PLATFORM_DOMAIN=localhost)
```

Create a platform superadmin:

```bash
SUPERADMIN_PASSWORD='a-long-password' python -m app.scripts.create_superadmin you@example.com "Your Name"
```

## Run the web app

```bash
cd apps/web && cp .env.example .env.local && npm install && npm run dev
```

Storefronts resolve by hostname: `http://farm.localhost:3000` shows tenant `farm` (browsers resolve `*.localhost` to 127.0.0.1).

## Everything with Docker

```bash
cp apps/api/.env.example apps/api/.env
docker compose -f infra/docker-compose.yml up --build
```

## Background worker

```
cd apps/api && python -m app.worker          # loops every WORKER_INTERVAL_SECONDS (default 60)
cd apps/api && python -m app.worker --once   # a single pass, e.g. from cron
```

`docker compose up` in `infra/` starts it alongside the API. It needs the same `.env` as the API.

## Checking everything in one go

On a machine with internet access: `bash verify.sh`. It installs dependencies, runs the API tests, type-checks and builds the web app, and writes `verify-report.txt`. Nothing in this repository had been executed when that script was added, so expect failures on the first run.
