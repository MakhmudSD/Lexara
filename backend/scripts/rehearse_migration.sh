#!/usr/bin/env bash
# Requires initialized Python dependencies and PostgreSQL binaries with pgvector.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="$(command -v "${PYTHON_BIN:-python}")"
scratch="$(mktemp -d /tmp/lex-pg.XXXXXX)"
server_pid=''
cleanup() {
  if [[ -n "$server_pid" ]]; then kill "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi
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
"${app_env[@]}" "$python_bin" -m alembic upgrade 018_workspace_description
"${pg_env[@]}" psql -XAtq -v ON_ERROR_STOP=1 -c "
  INSERT INTO users (id,email,hashed_password,created_at,updated_at)
  VALUES ('11111111-1111-4111-8111-111111111111','synthetic@example.invalid','not-a-real-hash',now(),now());
  INSERT INTO workspaces (id,name,created_at,updated_at)
  VALUES ('22222222-2222-4222-8222-222222222222','Synthetic workspace',now(),now());
  INSERT INTO documents (id,workspace_id,filename,content_type,file_size_bytes,storage_path,created_at,updated_at)
  VALUES ('33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222','synthetic.txt','text/plain',5,'synthetic.txt',now(),now());
  INSERT INTO document_chunks (id,document_id,chunk_index,text,embedding,has_embedding,created_at)
  VALUES ('44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333',0,'synthetic clause','[0.1,0.2]',true,now());"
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
legacy_chunk="SELECT count(*) FROM document_chunks WHERE text='synthetic clause' AND embedding::text='[0.1,0.2]'"
test "$("${pg_env[@]}" psql -XAtq -c "$legacy_chunk")" = 1
upgraded_chunk="SELECT count(*) FROM document_chunks WHERE text='synthetic clause' AND metadata='{}'::jsonb AND pgvector_embedding IS NULL"
test "$("${pg_env[@]}" psql -XAtq -c "$upgraded_chunk")" = 1
test "$("${pg_env[@]}" psql -XAtq -c "SELECT (to_regclass('document_chunks_pgvector_idx') IS NOT NULL)::text")" = true
"${pg_env[@]}" createdb lex_restore
"${pg_env[@]}" pg_restore --exit-on-error -d lex_restore "$scratch/legacy.dump"
test "$("${pg_env[@]}" psql -XAtq -d lex_restore -c 'SELECT version_num FROM alembic_version')" = 018_workspace_description
test "$("${pg_env[@]}" psql -XAtq -d lex_restore -c "$synthetic_count")" = 1
test "$("${pg_env[@]}" psql -XAtq -d lex_restore -c "$legacy_chunk")" = 1
# Prove an upgraded backup retains vector data, too, with no model call.
"${pg_env[@]}" psql -XAtq -v ON_ERROR_STOP=1 -c "UPDATE document_chunks SET pgvector_embedding=array_fill(0.1::real, ARRAY[1536])::vector WHERE text='synthetic clause';"
"${pg_env[@]}" pg_dump -Fc -f "$scratch/upgraded.dump"
"${pg_env[@]}" createdb lex_restore_head
"${pg_env[@]}" pg_restore --exit-on-error -d lex_restore_head "$scratch/upgraded.dump"
test "$("${pg_env[@]}" psql -XAtq -d lex_restore_head -c "SELECT vector_dims(pgvector_embedding) FROM document_chunks WHERE text='synthetic clause'")" = 1536
printf '%s\n'  'PASS: startup upgraded 018 to 020; user and legacy chunk survived; pre/post-upgrade backups restored separately including the 1536-dimension vector.'
