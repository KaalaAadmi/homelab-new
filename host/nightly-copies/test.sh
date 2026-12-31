#!/bin/bash
# Test of the nightly copies in a throwaway VM: every named volume the compose files declare, SQLite
# databases written to while they are copied, and the alert. NEVER run it on the real box.
#   sudo touch /etc/homelab-test-vm && sudo host/nightly-copies/test.sh   (needs docker, sqlite3, python3-yaml)
set -euo pipefail
[ -f /etc/homelab-test-vm ] || { echo "not a test VM: refusing" >&2; exit 1; }
[ -z "$(docker volume ls -q)" ] || { echo "volumes exist already: use a fresh VM" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
repo="$here/../.."
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
t=$(mktemp -d)
cleanup() {
  touch "$t/stop"; kill $(jobs -p) 2>/dev/null || true; wait 2>/dev/null || true
  docker volume ls -q | xargs -r docker volume rm >/dev/null
  rm -rf "$t"
}
trap cleanup EXIT
mp() { docker volume inspect -f '{{.Mountpoint}}' "$1"; }

# every declared volume, one anonymous one, and databases in folders and in a volume
declared=$(PYTHONPATH="$repo/scripts" python3 -B -c 'from check_backup_plan import named_volumes; print(*named_volumes())')
for v in $declared; do docker volume create "$v" >/dev/null; echo "data of $v" >"$(mp "$v")/a file"; done
anonymous=$(docker volume create)
mkdir -p "$t"/volumes/{vaultwarden,homeassistant,portainer,postgres/data,old}
printf 'bbolt, not SQLite' >"$t/volumes/portainer/portainer.db"
sqlite3 "$t/volumes/postgres/data/raw.db" 'CREATE TABLE t(a)'      # pruned
sqlite3 "$t/volumes/old/odd-name" 'CREATE TABLE t(a); INSERT INTO t VALUES (1)'   # found by content

cp "$t/volumes/old/odd-name" "$t/volumes/old/x.db.before-restore"   # a restore's leftover

cat >"$t/writer.py" <<'PY'
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=60, isolation_level=None)
db.execute(f"PRAGMA journal_mode={sys.argv[2]}")
db.execute("CREATE TABLE IF NOT EXISTS t(a INTEGER, b BLOB)")
db.executemany("INSERT INTO t VALUES(?,?)", [(n, os.urandom(2000)) for n in range(3000)])
open(sys.argv[1] + ".ready", "w").close()
while not os.path.exists(sys.argv[3]):
    db.execute("INSERT INTO t VALUES(1, randomblob(200))")
open(sys.argv[1] + ".done", "w").close()   # only reached without a single write error
PY
live=("$t/volumes/vaultwarden/db.sqlite3" "$t/volumes/homeassistant/home assistant's.db" "$(mp media_seerr-config)/db.sqlite3")
modes=(WAL DELETE WAL)
for i in 0 1 2; do python3 "$t/writer.py" "${live[$i]}" "${modes[$i]}" "$t/stop" & done
for f in "${live[@]}"; do until [ -e "$f.ready" ]; do sleep 0.2; done; chown 1234:1234 "$f"* 2>/dev/null || chown 1234:1234 "$f"; done   # a journal can vanish under us

port=8799
python3 -u -m http.server "$port" --bind 127.0.0.1 -d "$t" >"$t/push.log" 2>&1 &
sleep 1
# Immich: what can't be made again is mirrored; only old database dumps are ever deleted from the copy
mkdir -p "$t"/immich/{library,upload,profile,backups,thumbs,encoded-video}
for d in library upload profile backups thumbs encoded-video; do echo "$d" >"$t/immich/$d/first"; done
echo dump >"$t/immich/backups/old.sql.gz"
mkdir -p "$t"/volumes/wardrobe/{buy,cutouts}
cp "$t/volumes/old/odd-name" "$t/volumes/wardrobe/x.db"   # not even a database leaves this folder
echo coat >"$t/volumes/wardrobe/buy/coat.jpg"; echo cut >"$t/volumes/wardrobe/cutouts/coat.png"
echo "NIGHTLY_COPIES_PUSH_URL=http://127.0.0.1:$port/api/push/abc?status=up" >"$t/env"
run() { VOLUMES_DIR="$t/volumes" PUSH_ENV="$t/env" OUT="$t/out" DATA_MOUNT="${1:-/}" IMMICH_DIR="${immich:-$t/immich}" "$here/run.sh"; }
pushes() { grep -c "GET /api/push/abc?status=$1&" "$t/push.log" || true; }

run >"$t/run.log" 2>&1 || { cat "$t/run.log"; fail "the run"; }
[ "$(pushes up)" = 1 ] && [ "$(pushes down)" = 0 ] || fail "expected exactly one 'up'"
listed=$("$here/export-volumes.sh" --list)
for v in $declared; do
  if grep -qF "  [$v]=" "$here/export-volumes.sh"; then
    [ ! -e "$t/out/volumes/$v.tar" ] || fail "excluded $v was exported"
  else
    tar -xOf "$t/out/volumes/$v.tar" './a file' | grep -qF "data of $v" || fail "$v was not exported"
    grep -qx "$v" <<<"$listed" || fail "--list lacks $v"
  fi
done
[ ! -e "$t/out/volumes/$anonymous.tar" ] || fail "an anonymous volume was exported"
pass "every declared volume is exported or excluded"

for f in out/sqlite/vaultwarden/db.sqlite3 "out/sqlite/homeassistant/home assistant's.db" \
  out/sqlite/media_seerr-config/db.sqlite3 out/sqlite/old/odd-name; do
  [ "$(sqlite3 "$t/$f" 'PRAGMA integrity_check')" = ok ] || fail "bad or missing copy: $f"
done
[ "$(sqlite3 "$t/out/sqlite/vaultwarden/db.sqlite3" 'SELECT count(*)>=3000 FROM t')" = 1 ] || fail "rows missing"
[ ! -e "$t/out/sqlite/postgres" ] && [ ! -e "$t/out/sqlite/portainer" ] || fail "copied what it should skip"
grep -q 'not SQLite, skipped: .*portainer.db' "$t/run.log" || fail "the skipped file is not reported"
[ "$(stat -c '%u:%g' "$t/out/sqlite/vaultwarden/db.sqlite3")" = 1234:1234 ] || fail "the copy lost its owner"
for f in "${live[@]}"; do
  for g in "$f" "$f"-wal "$f"-shm; do [ ! -e "$g" ] || [ "$(stat -c %u "$g")" = 1234 ] || fail "owner changed: $g"; done
done
[ -z "$(find "$t/out/sqlite" -name '.copy.tmp*')" ] || fail "temporary files left"
[ ! -e "$t/out/sqlite/wardrobe" ] || fail "copied from the wardrobe folder into what goes to Drive"
[ ! -e "$t/out/sqlite/old/x.db.before-restore" ] || fail "copied a file a restore had set aside"
pass "live databases copied intact (WAL and rollback journal), owners kept"
touch "$t/stop"; sleep 2
for f in "${live[@]}"; do [ -e "$f.done" ] || fail "the writer of $f got an error"; done
pass "no writer saw an error"

copy="$t/out/immich-library"
for d in library upload profile backups; do [ "$(cat "$copy/$d/first")" = "$d" ] || fail "$d was not mirrored"; done
[ ! -e "$copy/thumbs" ] && [ ! -e "$copy/encoded-video" ] || fail "mirrored what Immich makes again"
rm "$t/immich/upload/first"; echo new >"$t/immich/upload/second"
rm "$t/immich/backups/old.sql.gz"; echo dump >"$t/immich/backups/new.sql.gz"   # Immich rotates its dumps
rm "$t/volumes/wardrobe/buy/coat.jpg"
run >"$t/run.log" 2>&1 || { cat "$t/run.log"; fail "the second run"; }
[ -f "$copy/upload/second" ] && [ -f "$copy/upload/first" ] || fail "new file missing, or a deleted one removed"
[ ! -e "$copy/backups/old.sql.gz" ] && [ -f "$copy/backups/new.sql.gz" ] || fail "the dumps are not mirrored"
# an empty backups folder (a new box) must not empty the copy
mv "$t/immich/backups" "$t/dumps"; mkdir "$t/immich/backups"
run >"$t/run.log" 2>&1 || { cat "$t/run.log"; fail "the run with no dumps"; }
[ -f "$copy/backups/new.sql.gz" ] || fail "an empty backups folder emptied the copy"
rmdir "$t/immich/backups"; mv "$t/dumps" "$t/immich/backups"
[ "$(cat "$t/out/wardrobe/buy/coat.jpg")" = coat ] && [ -f "$t/out/wardrobe/cutouts/coat.png" ] ||
  fail "wardrobe not copied, or a deleted picture removed from the copy"
mv "$copy" "$t/copy.kept"; mkdir "$t/empty"
immich="$t/empty" run >"$t/run.log" 2>&1 || fail "no Immich library yet"
[ ! -e "$copy" ] || fail "made an empty copy, which would block the restore's move"
mv "$t/copy.kept" "$copy"
: >"$t/push.log"; run >/dev/null 2>&1
pass "Immich: deleted photos kept, old dumps gone, no thumbs; wardrobe copied, nothing removed"

good=$(sha256sum "$t/out/sqlite/old/odd-name")
head -c 4096 /dev/urandom | dd of="$t/volumes/old/odd-name" bs=1 seek=100 conv=notrunc status=none
rm "$t/out/volumes/media_seerr-config.tar"
run >"$t/run.log" 2>&1 && fail "a broken database did not fail the run"
[ "$(pushes down)" = 1 ] && [ "$(pushes up)" = 1 ] || fail "expected exactly one 'down'"
[ "$(sha256sum "$t/out/sqlite/old/odd-name")" = "$good" ] || fail "the last good copy was overwritten"
[ -e "$t/out/volumes/media_seerr-config.tar" ] || fail "the export did not run after the SQLite failure"
pass "a broken database: one alert, the rest still runs, the good copy stays"

run "$t/volumes" >"$t/run.log" 2>&1 && fail "ran without the data disk"
[ "$(pushes down)" = 2 ] || fail "no alert for a missing disk"
pass "no data disk: nothing written, one alert"
echo ALL PASSED
