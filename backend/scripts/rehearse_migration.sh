#!/usr/bin/env bash
# Requires initialized Python dependencies and PostgreSQL binaries with pgvector.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="$(command -v "${PYTHON_BIN:-python}")"
scratch="$(mktemp -d /tmp/lex-pg.XXXXXX)"
server_pid=''
cleanup() {
  if [[ -n "$server_pid" ]]; then kill "$server_pid" 2>/dev/null || true; fi
  pg_ctl -D "$scratch/pg" -m fast stop >/dev/null 2>&1 || true
  rm -rf "$scratch"
}
trap cleanup EXIT

# Do not inherit credentials, DNS targets, model or telemetry settings.
safe_env=(env -i LC_ALL=C "PATH=$PATH" "HOME=$scratch" PYTHON_DOTENV_DISABLED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1)
"${safe_env[@]}" initdb -D "$scratch/pg" -A trust --locale=C --encoding=UTF8 >/dev/null
"${safe_env[@]}" pg_ctl -D "$scratch/pg" -l "$scratch/pg.log" -o "-h '' -k $scratch" start >/dev/null || { cat "$scratch/pg.log"; exit 1; }
pg_env=("${safe_env[@]}" "PGHOST=$scratch" PGPORT=5432 PGDATABASE=lex_smoke "PGUSER=$(id -un)")
"${pg_env[@]}" createdb lex_smoke
app_env=("${safe_env[@]}" "DATABASE_URL=postgresql://$(id -un)@/lex_smoke?host=$scratch" JWT_SECRET_KEY=synthetic-rehearsal-only-never-production-key)
"${app_env[@]}" "$python_bin" -m alembic upgrade 019
"${pg_env[@]}" psql -XAtq -v ON_ERROR_STOP=1 -c "
  INSERT INTO users (id,email,hashed_password,created_at,updated_at)
  VALUES ('11111111-1111-4111-8111-111111111111','synthetic@example.invalid','not-a-real-hash',now(),now());"
"${pg_env[@]}" pg_dump -Fc -f "$scratch/legacy.dump"
# Socket-only Uvicorn: no fixed port and no request can reach another app.
"${app_env[@]}" "$python_bin" -m uvicorn app.main:app --uds "$scratch/http.sock" >"$scratch/app.log" 2>&1 &
server_pid=$!
for ((i=0; i<30; i++)); do
  if [[ -S "$scratch/http.sock" ]] && curl -fsS --unix-socket "$scratch/http.sock" http://localhost/health >"$scratch/health"; then break; fi
  if ! kill -0 "$server_pid" 2>/dev/null; then break; fi
  sleep 1
done
if [[ ! -s "$scratch/health" ]]; then cat "$scratch/app.log"; exit 1; fi
"${safe_env[@]}" "$python_bin" -c 'import json,sys; r=json.load(open(sys.argv[1])); assert r["status"] == r["db"] == "ok",r' "$scratch/health"
test "$("${pg_env[@]}" psql -XAtq -c 'SELECT version_num FROM alembic_version')" = 020_demo_campaigns
synthetic_count="SELECT count(*) FROM users WHERE email='synthetic@example.invalid'"
test "$("${pg_env[@]}" psql -XAtq -c "$synthetic_count")" = 1
"${pg_env[@]}" createdb lex_restore
"${pg_env[@]}" pg_restore --exit-on-error -d lex_restore "$scratch/legacy.dump"
test "$("${pg_env[@]}" psql -XAtq -d lex_restore -c 'SELECT version_num FROM alembic_version')" = 019
test "$("${pg_env[@]}" psql -XAtq -d lex_restore -c "$synthetic_count")" = 1
printf '%s\n' 'PASS: startup upgraded 019 to 020, preserved the synthetic user, and restored the pre-upgrade dump separately.'
