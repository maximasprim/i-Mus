#!/usr/bin/env bash
# One-shot check for a machine with internet access. Installs dependencies, runs the API tests, type-checks and
# builds the web app, and writes everything to verify-report.txt so it can be pasted back for fixing.
# Usage:  bash verify.sh        (needs Python 3.12+ and Node 20+)
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
OUT="$ROOT/verify-report.txt"
: > "$OUT"
section() { printf '\n===== %s =====\n' "$1" | tee -a "$OUT"; }
run() { printf '$ %s\n' "$*" >> "$OUT"; "$@" >> "$OUT" 2>&1; local rc=$?; printf '[exit %s]\n' "$rc" | tee -a "$OUT"; return $rc; }

section "API: install"
cd "$ROOT/apps/api" || exit 1
python3 -m venv .venv >> "$OUT" 2>&1
# shellcheck disable=SC1091
source .venv/bin/activate
run pip install -q -r requirements-dev.txt

section "API: tests (full output, no early stop)"
run python -m pytest -q -p no:cacheprovider --tb=short

section "API: undefined-name scan (rough; __file__ hits are expected)"
run python "$ROOT/tools/undef_check.py" app

section "API: imports and call signatures"
run python "$ROOT/tools/import_check.py" .
run python "$ROOT/tools/call_check.py" .

section "API: app imports and migrations chain"
run python -c "import app.main; print('app imports ok')"
run python -c "from alembic.config import Config; from alembic.script import ScriptDirectory; s=ScriptDirectory.from_config(Config('alembic.ini')); print('heads:', s.get_heads())"

if [ -n "${TEST_POSTGRES_URL:-}" ]; then
  section "API: Postgres RLS tests and migration round trip (EMPTY scratch database only)"
  cd "$ROOT/apps/api" || exit 1
  run python -m pytest -q -p no:cacheprovider --tb=short tests/test_rls_postgres.py
else
  section "API: Postgres RLS tests skipped (set TEST_POSTGRES_URL to an empty scratch database to run them)"
fi

section "WEB: accessibility scan (rough static check)"
run python3 "$ROOT/tools/a11y_scan.py" "$ROOT/apps/web/src"

section "DOCS: database diagram is up to date"
run python3 "$ROOT/tools/make_erd.py" --check

section "WEB: install, typecheck, build"
cd "$ROOT/apps/web" || exit 1
run npm install --no-audit --no-fund
run npm run typecheck
run npm run build

section "SUMMARY"
grep -E "passed|failed|error" "$OUT" | tail -5 | tee -a /dev/null
echo "Report written to $OUT. Send that file back."
