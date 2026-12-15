#!/usr/bin/env bash
# The monthly restore test of the database backup (D-204). The ccp-restore-check timer runs it as
# ccp; by hand:
#   deploy/aws/restore_check.sh                        the newest dump in the bucket
#   RESTORE_FILE=<file> deploy/aws/restore_check.sh    a dump file on this machine (CI)
# The dump is checked against its SHA-256 (backup-download), restored into a throwaway PostgreSQL
# container with no network (pg_restore stops at the first error), and checked: its migration is
# one of this code's, and it has users. Then the container and the file are deleted. The live
# database is never opened. The result goes to OPS_LOG: "restore-check: ok ..." (also emailed to
# ALERT_EMAIL, as the monthly report) or "restore-check: FAILED ..." (ccp-alerts emails it).
set -euo pipefail

AWS_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$AWS_DIR/../.." && pwd)"
MIGRATIONS="$REPO/backend/app/db/migrations/versions"
compose() { bash "$AWS_DIR/compose.sh" "$@"; }

say() {
  echo "restore-check: $*"
  if [ -n "${OPS_LOG:-}" ]; then echo "$(date -u +%FT%TZ) restore-check: $*" >> "$OPS_LOG" || true; fi
}
fail() { say "FAILED: $*"; exit 1; }

if [ -z "${RESTORE_FILE:-}" ] && [ ! -f "$AWS_DIR/.state/live" ]; then
  echo "restore-check: nothing deployed yet"
  exit 0
fi

box="ccp-restore-check-$$"
work="$(mktemp -d)"
# The throwaway database holds a whole copy of the live data, in the volume the image declares:
# it goes with the container (-v), never left on the disk. One left by a run that was killed
# outright (no EXIT trap) goes at the next start (D-207).
cleanup() {
  docker rm -fv "$box" > /dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
docker ps -aq --filter name=ccp-restore-check- | xargs -r docker rm -fv > /dev/null 2>&1 || true

if [ -n "${RESTORE_FILE:-}" ]; then
  key="$RESTORE_FILE"
  cp "$RESTORE_FILE" "$work/db.dump" || fail "cannot read $RESTORE_FILE"
else
  key="$(compose exec -T api python -m app.cli backup-list | tail -n 1 | cut -d' ' -f1)" \
    || fail "cannot list the stored dumps"
  [ -n "$key" ] || fail "no dump is stored"
  compose exec -T api python -m app.cli backup-download "$key" > "$work/db.dump" \
    || fail "$key could not be downloaded, or does not match its SHA-256"
fi
[ -s "$work/db.dump" ] || fail "$key is empty"

# The image the backups are made with (pgtools), so pg_restore reads what pg_dump wrote.
image="$(compose --profile tools config --images | grep -m 1 '^postgres:' || true)"
[ -n "$image" ] || fail "no postgres image in the compose files"
# As the image's postgres user, with no Linux powers (CLAUDE.md rule 9): the image allows --user.
docker run -d --name "$box" --network none --memory 768m --cpus 1 --pids-limit 256 \
  --user postgres --cap-drop ALL --security-opt no-new-privileges \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=restore_check "$image" > /dev/null \
  || fail "the throwaway database did not start"
# Over TCP: during its first start the image runs a temporary server on the socket only.
ready=""
for _ in $(seq 1 60); do
  if docker exec "$box" pg_isready -q -h 127.0.0.1 -U postgres -d restore_check; then
    ready=1
    break
  fi
  sleep 2
done
[ -n "$ready" ] || fail "the throwaway database did not become ready"

# pg_restore's own words stay in the journal (they can quote rows); the log and email get a summary.
if ! docker exec -i "$box" pg_restore -h 127.0.0.1 -U postgres --dbname=restore_check \
  --no-owner --no-privileges --exit-on-error < "$work/db.dump" > "$work/restore.out" 2>&1; then
  cat "$work/restore.out" >&2
  fail "$key did not restore (pg_restore stopped at an error; journalctl -u ccp-restore-check)"
fi

q() { docker exec "$box" psql -XAtq -v ON_ERROR_STOP=1 -h 127.0.0.1 -U postgres -d restore_check -c "$1"; }
version="$(q 'SELECT version_num FROM alembic_version')" || fail "$key has no migration table"
case "$version" in '' | *[!A-Za-z0-9_]*) fail "$key has no usable migration number" ;; esac
grep -qsE "^revision(: str)? = \"$version\"" "$MIGRATIONS"/*.py \
  || fail "$key is at migration '$version', which this code does not have"
tables="$(q "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")" \
  || fail "$key: the restored tables cannot be counted"
for t in users projects participants tasks; do
  n="$(q "SELECT count(*) FROM $t")" || fail "$key has no $t table"
  printf -v "$t" '%s' "$n"
done
[ "$users" -gt 0 ] || fail "$key restored with no users"
size="$(stat -c %s "$work/db.dump")"

summary="ok: $key ($size bytes) restored into a throwaway database: $tables tables, $users users, $projects projects, $participants participants, $tasks tasks; migration $version"
say "$summary"
printf '%s\n' "$summary" "The throwaway database and the downloaded file are deleted again; the live database was not touched." \
  | compose exec -T api python -m app.cli alert-send --subject "Monthly backup restore test passed" \
  || echo "restore-check: the report could not be emailed (the result is in the log)" >&2
