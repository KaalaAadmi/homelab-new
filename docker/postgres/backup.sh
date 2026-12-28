#!/bin/bash
# Dumps every app database to BACKUP_DIR (.env; /mnt/data/backups/postgres) as <db>-<date>.dump and
# keeps 14 days.
# Run it by hand, or nightly with the systemd timer in the README.
#
# If BACKUP_PUSH_URL is set in this folder's .env, it also checks in with an Uptime Kuma Push
# monitor: "up" when the backup worked, "down" straight away when it failed. If the backup never
# runs at all (box off, timer broken), the monitor goes down by itself once its interval passes.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

push_url=""
if [[ -f "$here/.env" ]]; then
  push_url="$( (grep -E '^BACKUP_PUSH_URL=' "$here/.env" || true) | tail -n1 | cut -d= -f2- | tr -d '"'"'"' ')"
fi
push_url="${push_url%%\?*}"   # keep only .../api/push/<token>; we add our own status and msg

push() {  # push up|down "message with %20 for spaces"
  [[ -n "$push_url" ]] || return 0
  curl -fsS -m 10 --retry 3 -o /dev/null "$push_url?status=$1&msg=$2" \
    || echo "warning: could not reach Uptime Kuma at $push_url" >&2
}

if out="$(docker exec postgres bash -c '
  set -euo pipefail
  stamp=$(date +%F)
  dbs=$(psql -U postgres -Atc "SELECT datname FROM pg_database WHERE datname NOT IN ('"'"'postgres'"'"','"'"'template0'"'"','"'"'template1'"'"')")
  for db in $dbs; do
    pg_dump -U postgres -Fc "$db" > "/backups/$db-$stamp.dump"
    echo "dumped $db"
  done
  pg_dumpall -U postgres --globals-only > "/backups/globals-$stamp.sql"
  find /backups -name "*.dump" -mtime +14 -delete
  find /backups -name "globals-*.sql" -mtime +14 -delete
' 2>&1)"; then
  echo "$out"
  count="$(grep -c '^dumped ' <<<"$out" || true)"
  push up "$count%20databases%20backed%20up"
else
  status=$?
  echo "$out" >&2
  echo "backup FAILED (exit $status)" >&2
  push down "Postgres%20backup%20failed.%20See%20journalctl%20--user%20-u%20postgres-backup"
  exit "$status"
fi
