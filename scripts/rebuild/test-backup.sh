#!/bin/bash
# Test of backup.sh in a throwaway VM: builds a fake box (home, stacks, databases, a named volume,
# a hard link, names with spaces), backs it up, and checks --verify catches a change.
# It creates containers called "postgres" and "immich_postgres": NEVER run it on the real box.
#   sudo touch /etc/homelab-test-vm && scripts/rebuild/test-backup.sh   (needs docker, age, expect)
set -euo pipefail
[ -f /etc/homelab-test-vm ] || { echo "not a test VM: refusing" >&2; exit 1; }
[ -z "$(docker ps -aq)" ] || { echo "containers exist already: use a fresh VM" >&2; exit 1; }
repo="$(cd "$(dirname "$0")/../.." && pwd)"
export TARGET=${TARGET:-/mnt/data}
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

# ---- the fake box ---------------------------------------------------------------------------
mkdir -p ~/homelab ~/volumes/{vaultwarden,homeassistant,postgres-backups,"with space"} ~/vault ~/projects/demo \
  ~/data/{torrents/movies,media/movies,immich/backups}
cp -r "$repo"/{docker,scripts,host} ~/homelab/
echo "FAKE=only-a-test" >~/homelab/docker/ai/.env
echo "a note" >"$HOME/vault/My Note.md"
echo "key material stand-in" >~/volumes/vaultwarden/rsa_key.pem
echo "x" >~/volumes/"with space"/"a file.txt"
head -c 2000000 /dev/urandom >"$HOME/data/torrents/movies/A Film (2020).mkv"
ln -f "$HOME/data/torrents/movies/A Film (2020).mkv" "$HOME/data/media/movies/A Film (2020).mkv"
sudo mkdir -p /var/lib/tailscale
echo '{"_machinekey":"test-only"}' | sudo tee /var/lib/tailscale/tailscaled.state >/dev/null

stack() {  # stack <project> ; compose file on stdin
  mkdir -p ~/fake/"$1" && cat >~/fake/"$1"/compose.yaml && docker compose -p "$1" -f ~/fake/"$1"/compose.yaml up -d --wait --quiet-pull
}
stack postgres <<EOF
services:
  postgres:
    image: postgres:17-alpine
    container_name: postgres
    environment: {POSTGRES_PASSWORD: test}
    volumes: ["$HOME/volumes/postgres-backups:/backups", "$HOME/volumes/postgres:/var/lib/postgresql/data"]
    healthcheck: {test: [CMD, pg_isready, -U, postgres, -h, 127.0.0.1], interval: 2s, retries: 30}
EOF
stack immich <<EOF
services:
  database:
    image: postgres:17-alpine
    container_name: immich_postgres
    environment: {POSTGRES_PASSWORD: test}
    volumes: ["$HOME/volumes/immich/postgres:/var/lib/postgresql/data"]
    healthcheck: {test: [CMD, pg_isready, -U, postgres, -h, 127.0.0.1], interval: 2s, retries: 30}
EOF
stack media <<EOF
services:
  gluetun: {image: "alpine:3", command: sleep infinity, init: true}
  deluge: {image: "alpine:3", command: sleep infinity, init: true, network_mode: "service:gluetun", depends_on: [gluetun]}
  seerr: {image: "alpine:3", command: sleep infinity, init: true, volumes: ["seerr-config:/app/config"]}
volumes:
  seerr-config:
EOF
docker exec postgres psql -U postgres -qc 'CREATE DATABASE kan' -c '\c kan' -c 'CREATE TABLE t AS SELECT 42 AS answer'
docker exec immich_postgres psql -U postgres -qc 'CREATE TABLE photos AS SELECT 7 AS n'
docker exec media-seerr-1 sh -c 'echo "volume data" >"/app/config/a file" && ln /app/config/"a file" /app/config/link && chown -R 1234:1234 /app/config'

# ---- run it ---------------------------------------------------------------------------------
run() {  # run backup.sh, answering its questions
  CMD="$*" expect -c '
    set timeout 600
    spawn {*}$env(CMD)
    expect {
      "Type yes to go on: " { send "yes\r"; exp_continue }
      -re {Enter passphrase[^\n]*: } { send "test-passphrase-only\r"; exp_continue }
      -re {Confirm passphrase: } { send "test-passphrase-only\r"; exp_continue }
      eof
    }
    exit [lindex [wait] 3]
  '
}
backup="$repo/scripts/rebuild/backup.sh"
run "$backup" || fail "live run"
"$backup" --verify || fail "verify after live run"
pass "live run and verify"

rm "$HOME/volumes/with space/a file.txt"   # deleted between the runs
before=$(docker ps -q | sort)
out=$(run "$backup" --final) || fail "final run"
[ -z "$(docker ps -q)" ] || fail "--final left something running"
grep -qF "Stacks left stopped. Run \`scripts/rebuild/backup.sh --start\`" <<<"$out" || fail "--final does not say how to start again"
"$backup" --verify || fail "verify after final run"
pass "final run stopped, topped up and left everything stopped"
out=$(run "$backup" --final 2>&1) && fail "a second --final ran with the databases down"
grep -qF -- '--start' <<<"$out" || fail "the second --final does not point at --start"
# the order stacks come back in is the README's: record the docker events
sleep 1; since=$(date +%s)
"$backup" --start || fail "--start"
[ "$(docker ps -q | sort)" = "$before" ] || fail "--start did not bring back exactly what ran before"
order=$(docker events --since "$since" --until "$(($(date +%s) + 1))" --filter event=start \
  --format '{{index .Actor.Attributes "com.docker.compose.project"}}' | uniq | xargs)
[ "$order" = "postgres media immich" ] || fail "started in the wrong order: $order"
"$backup" --verify || fail "verify after --start"
"$backup" --start && fail "a second --start had nothing to do but succeeded"
pass "--start brings back the same containers, in order"

r="$TARGET/rebuild"
[ ! -e "$r/home/volumes/with space/a file.txt" ] || fail "deleted file is still in the mirror"
sudo find "$r/superseded" -name 'a file.txt' | grep -q . || fail "deleted file was not kept"
a=$(sudo stat -c %i "$TARGET/data/torrents/movies/A Film (2020).mkv")
b=$(sudo stat -c %i "$TARGET/data/media/movies/A Film (2020).mkv")
[ "$a" = "$b" ] || fail "hard link lost"
sudo tar -tvf "$r/volumes/media_seerr-config.tar" | grep -q '1234/1234' || fail "volume owner lost"
grep -qP '^media_seerr-config\tmedia\tseerr-config$' "$r/volumes/volumes.tsv" || fail "volume owner project not noted"
[ "$(cat "$r/ids")" = "$(id -u) $(id -g) $(id -un)" ] || fail "ids"
[ -s "$r/tailscale/tailscaled.state" ] && sudo test -s "$r/etc/ssh/ssh_host_ed25519_key" || fail "tailscale state or host keys"
pass "mirror, hard link, volume, ids, /etc"

list=$(cd "$r" && expect -c 'log_user 0; spawn sh -c "age -d essentials-*.tar.age | tar -tzf - >/tmp/essentials.list"
  expect -re {Enter passphrase[^\n]*: }; send "test-passphrase-only\r"; expect eof' && cat /tmp/essentials.list)
for want in home/homelab/docker/ai/.env 'home/vault/My Note.md' home/volumes/vaultwarden/rsa_key.pem immich-all.sql.gz \
  tailscale/tailscaled.state etc/ssh/ssh_host_ed25519_key 'kan-'; do
  grep -qF "$want" <<<"$list" || fail "essentials lack $want"
done
pass "essentials decrypt and hold the small things"

echo tampered | sudo tee -a "$r/home/vault/My Note.md" >/dev/null
"$backup" --verify && fail "verify did not see a changed file"
sudo truncate -s -9 "$r/home/vault/My Note.md"
"$backup" --verify >/dev/null || fail "the undo did not restore the file"
touch_extra="$TARGET/data/torrents/movies/extra"; sudo touch "$touch_extra"
"$backup" --verify && fail "verify did not see an extra file"
sudo rm "$touch_extra"
pass "verify fails on a change and on an extra file"
sudo chattr +i "$r/MANIFEST.data"   # a --final run that dies after the stacks are down
out=$(run "$backup" --final 2>&1) && fail "the broken run reported success"
sudo chattr -i "$r/MANIFEST.data"
[ -z "$(docker ps -q)" ] || fail "expected everything to be stopped"
grep -qF -- 'backup.sh --start' <<<"$out" || fail "the half-way message does not point at --start"
"$backup" --start || fail "--start after a half-way failure"
[ "$(docker ps -q | sort)" = "$before" ] || fail "--start misses a container after a half-way failure"
pass "a half-way failure can be undone with --start"
echo ALL PASSED
