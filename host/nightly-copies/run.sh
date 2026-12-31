#!/bin/bash
# The 03:45 job (nightly-copies.timer, as root): the SQLite copies, the named volumes, then Immich's
# photos. All run
# even if one fails, and Uptime Kuma hears once: "up", or "down" with what broke.
# VOLUMES_DIR: the apps' folders. IMMICH_DIR: Immich's library (empty: none). PUSH_ENV: the file with NIGHTLY_COPIES_PUSH_URL.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
DATA_MOUNT="${DATA_MOUNT:-/mnt/data}"
OUT="${OUT:-$DATA_MOUNT/backups}"

push_url=""
if [ -f "${PUSH_ENV:-}" ]; then
  push_url="$(grep -E '^NIGHTLY_COPIES_PUSH_URL=' "$PUSH_ENV" | tail -n1 | cut -d= -f2- | tr -d '"'"'"' ')"
fi
push_url="${push_url%%\?*}"

finish() {  # finish up|down <message with %20 for spaces>
  if [ -n "$push_url" ]; then
    curl -fsS -m 10 --retry 3 -o /dev/null "$push_url?status=$1&msg=$2" ||
      echo "warning: could not reach Uptime Kuma at $push_url" >&2
  fi
  [ "$1" = up ] && exit 0
  exit 1
}

# the disk is mounted with nofail: without this a missing one would fill the system disk
mountpoint -q "$DATA_MOUNT" || { echo "$DATA_MOUNT is not mounted" >&2; finish down "Nightly%20copies:%20data%20disk%20not%20mounted"; }

failed=""
roots=()
if volumes="$("$here/export-volumes.sh" --list)"; then
  while read -r v; do
    [ -z "$v" ] || roots+=("$v=$(docker volume inspect -f '{{.Mountpoint}}' "$v")")
  done <<<"$volumes"
fi
python3 "$here/sqlite-copy.py" "$OUT/sqlite" "${VOLUMES_DIR:?}" "${roots[@]}" || failed="SQLite%20copies"
"$here/export-volumes.sh" "$OUT/volumes" || failed="${failed:+$failed%20and%20}volume%20export"

# The second copy of the photos: the folders Immich says to back up (thumbs and encoded-video are made
# again). No --delete, so a photo removed by mistake stays. 24: a file moved while being copied.
folders=()
for d in library upload profile backups; do
  [ ! -d "${IMMICH_DIR:-}/$d" ] || folders+=("$IMMICH_DIR/$d")
done
if ((${#folders[@]})); then
  rc=0
  mkdir -p "$OUT/immich-library" && rsync -a "${folders[@]}" "$OUT/immich-library/" || rc=$?
  ((rc == 0 || rc == 24)) || failed="${failed:+$failed%20and%20}Immich%20photos"
fi

[ -z "$failed" ] || finish down "Failed:%20$failed.%20See%20journalctl%20-u%20nightly-copies"
finish up "SQLite%20copies,%20volumes%20and%20photos%20saved"
