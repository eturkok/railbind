#!/usr/bin/env bash
# Creates its own disposable TLS cluster. Never uses an external database or an existing cluster.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
unset PGDATABASE PGHOST PGHOSTADDR PGSERVICE PGPORT PGUSER PGPASSWORD PGOPTIONS PGSSLMODE
bin="$(find /usr/lib/postgresql -path '*/bin/pg_ctl' -type f | sort -V | tail -1)"
test -x "$bin"
export PATH="$(dirname "$bin"):$PATH"
dir="$(mktemp -d)"
cleanup() {
  pg_ctl -D "$dir/rebuilt" -m immediate stop >/dev/null 2>&1 || true
  pg_ctl -D "$dir/standby" -m immediate stop >/dev/null 2>&1 || true
  pg_ctl -D "$dir/db" -m immediate stop >/dev/null 2>&1 || true
  rm -rf -- "$dir"
}
trap cleanup EXIT
export PGHOST="$dir" PGPORT=55438 PGUSER=ci_owner
initdb --pgdata="$dir/db" --username=ci_owner --auth-local=trust --auth-host=scram-sha-256 \
  --encoding=UTF8 --no-locale >/dev/null
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' \
  -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
  -keyout "$dir/db/server.key" -out "$dir/db/server.crt" 2>/dev/null
chmod 600 "$dir/db/server.key"
pg_ctl -D "$dir/db" -l "$dir/pg.log" -o "-p $PGPORT -k $dir -h 127.0.0.1 -c ssl=on" -w start
createdb railbind
createdb railbind_dev
owner_pw="$(openssl rand -hex 32)"
admin_pw="$(openssl rand -hex 32)"
runtime_pw="$(openssl rand -hex 32)"
reader_pw="$(openssl rand -hex 32)"
relay_pw="$(openssl rand -hex 32)"
psql -X -v ON_ERROR_STOP=1 -d railbind <<SQL
ALTER ROLE ci_owner PASSWORD '$owner_pw';
CREATE ROLE rb_admin LOGIN PASSWORD '$admin_pw';
CREATE ROLE rb_runtime LOGIN PASSWORD '$runtime_pw';
CREATE ROLE rb_reader LOGIN PASSWORD '$reader_pw';
CREATE ROLE rb_relay LOGIN PASSWORD '$relay_pw';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
suffix="@127.0.0.1:$PGPORT/railbind?sslmode=verify-full&sslrootcert=$dir/db/server.crt"
export RB_DATABASE="postgresql://ci_owner:$owner_pw$suffix"
export CI_ADMIN_DSN="postgresql://rb_admin:$admin_pw$suffix"
export CI_RELAY_DSN="postgresql://rb_relay:$relay_pw$suffix"
export CI_RUNTIME_DSN="postgresql://rb_runtime:$runtime_pw$suffix"
export PYTHONPATH="$PWD/backend" RB_ENV=production RB_TENANT=pilot
.venv/bin/python -m railbind.migrate
psql -X -v ON_ERROR_STOP=1 -v admin_role=rb_admin -v runtime_role=rb_runtime \
  -d railbind -f deploy/postgres/grants.sql
RAILBIND_DISPOSABLE_CI=1 .venv/bin/python backend/tests/test_production.py
psql -X -v ON_ERROR_STOP=1 -v relay_role=rb_relay -d railbind -f deploy/postgres/relay.sql
export CI_DEV_DSN="postgresql://ci_owner:$owner_pw@127.0.0.1:$PGPORT/railbind_dev?sslmode=verify-full&sslrootcert=$dir/db/server.crt"
CI_OWNER_DSN="$RB_DATABASE" RAILBIND_DISPOSABLE_CI=1 .venv/bin/python -m pytest -q -v backend/tests/ci_journal.py backend/tests/ci_delivery_tls.py
psql -X -v ON_ERROR_STOP=1 -v audit_reader=rb_reader -d railbind -f deploy/postgres/audit-reader.sql
export RB_AUDIT_DSN="postgresql://rb_reader:$reader_pw$suffix"
.venv/bin/python - <<'PYTEST'
from datetime import datetime, timezone
import os
import psycopg
from scripts.archive_audit import rows
with psycopg.connect(os.environ["RB_AUDIT_DSN"]) as conn:
    kinds = {kind for kind, _ in rows(conn, "pilot", datetime.now(timezone.utc).date())}
    assert kinds == {"decision", "catalog"}
    assert conn.execute("SELECT has_table_privilege('events', 'DELETE')").fetchone() == (False,)
PYTEST
.venv/bin/python scripts/archive_audit.py export \
  "$dir/previous-day" --tenant pilot --day "$(date -u -d yesterday +%F)"
.venv/bin/python scripts/archive_audit.py verify "$dir/previous-day"
pg_dump -Fc -d railbind -f "$dir/backup.dump"
createdb recovery
pg_restore --single-transaction --exit-on-error -d recovery "$dir/backup.dump"
query='SELECT rev,md5(body),(SELECT count(*) FROM events),(SELECT count(*) FROM audit),(SELECT count(*) FROM rb_outbox),(SELECT count(ack_ms) FROM rb_outbox) FROM catalog'
before="$(psql -XAt -v ON_ERROR_STOP=1 -d railbind -c "$query")"
after="$(psql -XAt -v ON_ERROR_STOP=1 -d recovery -c "$query")"
test -n "$before" && test "$before" = "$after"
echo "Isolated backup and recovery matched the original catalog and counts"

# Reuse only the disposable cluster above. Local replication uses its private Unix socket.
touch "$dir/railbind-disposable"
pg_basebackup --checkpoint=fast -D "$dir/standby" -X stream -R -h "$dir" -p "$PGPORT" -U ci_owner
pg_ctl -D "$dir/standby" -l "$dir/standby.log" \
  -o "-p 55439 -k $dir -h 127.0.0.1 -c ssl=on -c hot_standby=on" -w start
RAILBIND_DISPOSABLE_CI=1 .venv/bin/python backend/tests/ci_failover.py
