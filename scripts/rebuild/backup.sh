#!/bin/bash
# Copies everything the Ubuntu rebuild needs from this box onto the new disk.
#
#   ./backup.sh            the long copy, while everything runs
#   ./backup.sh --final    on reinstall day: stops every stack, tops up, LEAVES THEM STOPPED
#   ./backup.sh --start    starts what --final stopped (only if you are not reinstalling now)
#   ./backup.sh --verify   compares the backup with its MANIFEST
#
# Run it as your own user (it asks for sudo). TARGET defaults to /mnt/data.
# Nothing is ever deleted: files that changed or vanished since the last run move to
# rebuild/superseded/<run>/.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
TARGET="${TARGET:-/mnt/data}"
REBUILD="$TARGET/rebuild"
TAR_IMAGE=alpine:3
stamp="$(date +%F-%H%M%S)"
old="$REBUILD/superseded/$stamp"
record="$REBUILD/stopped"   # "id project" of what --final stopped; not part of the MANIFEST
final=0 verify=0 start=0

die() { echo "ERROR: $*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }

case "${1:-}" in
  "") ;;
  --final) final=1 ;;
  --verify) verify=1 ;;
  --start) start=1 ;;
  *) die "usage: $0 [--final|--start|--verify]" ;;
esac
[ "$(id -u)" -ne 0 ] || die "run as your own user, not root: \$HOME must be yours"

if ((verify)); then
  exec sudo python3 "$here/manifest.py" verify "$TARGET"
fi

if ((start)); then
  [ -s "$record" ] || die "nothing to start: no --final run left a list in $record"
  # README order (stacks.txt), containers this repo does not know about last
  mapfile -t left < <(awk 'NR == FNR { if ($0 !~ /^[ \t]*(#|$)/) pos[$1] = ++n; next }
      !seen[$1]++ { print (($2 in pos) ? pos[$2] : 999), FNR, $1 }' "$here/stacks.txt" "$record" |
    sort -k1n -k2n | awk '{print $3}')
  for _ in 1 2 3; do   # a container can need another one first (deluge needs gluetun)
    failed=()
    for id in "${left[@]}"; do docker start "$id" >/dev/null || failed+=("$id"); done
    left=("${failed[@]}")
    ((${#left[@]})) || break
    sleep 10
  done
  ((${#left[@]} == 0)) || die "did not start: docker start ${left[*]}"
  mv "$record" "$record.started-$stamp"
  echo "The stacks run again. Anything saved from now on is NOT in the backup."
  exit
fi

# ---- checks -------------------------------------------------------------------------------
for tool in docker rsync age python3 findmnt gzip; do
  command -v "$tool" >/dev/null || die "$tool is not installed (sudo dnf install $tool)"
done
[ "$(findmnt -no FSTYPE --mountpoint "$TARGET" || true)" = ext4 ] || die "$TARGET is not a mounted ext4 filesystem"
for d in homelab volumes data; do
  [ -n "$(ls -A "$HOME/$d" 2>/dev/null)" ] || die "$HOME/$d is missing or empty: not backing up over a good copy"
done
[ ! "$HOME/data" -ef "$TARGET/data" ] || die "$HOME/data already is $TARGET/data: this box has been rebuilt"
running() { docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -qx true; }
for c in postgres immich_postgres; do
  running "$c" || die "container $c is not running: its database gets dumped. Start its stack first (after --final: $0 --start)"
done

sudo -v
while sleep 50; do sudo -n true 2>/dev/null || true; done &
keepalive=$!
stopping=0 done_ok=0
cleanup() {
  kill "$keepalive" 2>/dev/null || true
  if ((stopping && !done_ok)); then
    echo >&2
    echo "STOPPED HALF WAY. To start again what was running: $0 --start" >&2
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

mapfile -t volumes < <(docker volume ls -q | grep -vxE '[0-9a-f]{64}' || true)
home_items=()
for item in homelab volumes vault projects .ssh .config/systemd/user .gitconfig; do
  [ -e "$HOME/$item" ] && home_items+=("$item")
done

# ---- the plan -----------------------------------------------------------------------------
say "Measuring (a few minutes on a big library)"
mountpoints=()
for v in "${volumes[@]}"; do mountpoints+=("$(docker volume inspect -f '{{.Mountpoint}}' "$v")"); done
sources=()
for item in "${home_items[@]}"; do sources+=("$HOME/$item"); done
sources+=("$HOME/data" "${mountpoints[@]}")
need=$(sudo du -skc "${sources[@]}" | tail -n1 | cut -f1)
copied=()
for d in "$REBUILD/home" "$REBUILD/volumes" "$TARGET/data"; do [ -d "$d" ] && copied+=("$d"); done
have=0
((${#copied[@]})) && have=$(sudo du -skc "${copied[@]}" | tail -n1 | cut -f1)
free=$(df -k --output=avail "$TARGET" | tail -n1 | tr -d ' ')
extra=$((need > have ? need - have : 0))
margin=${MARGIN_KB:-$((1048576 + need / 50))}

cat <<EOF

Plan ($([ $final = 1 ] && echo "FINAL: every running container gets stopped" || echo "live copy, nothing stops"))
  to      $TARGET  ($((free / 1024)) MiB free)
  home    ${home_items[*]}
  data    ~/data -> $TARGET/data
  volumes ${volumes[*]:-none}
  plus    database dumps, /etc files, Tailscale state, inventory, essentials-$(date +%F).tar.age
  size    $((need / 1024)) MiB, of which $((have / 1024)) MiB is already there
EOF
# Bind mounts that none of the copied folders hold would be lost.
outside=$(docker ps -aq | xargs -r docker inspect -f '{{$n := .Name}}{{range .Mounts}}{{if eq .Type "bind"}}{{$n}} {{.Source}}{{"\n"}}{{end}}{{end}}' |
  grep . | grep -vE " (/|/(var/run|run|etc|proc|sys|dev|var/lib/docker)(/.*)?|$HOME/(homelab|volumes|vault|projects|data)(/.*)?)$" || true)
[ -z "$outside" ] || printf '\nWARNING: these folders are mounted into containers but NOT copied:\n%s\n' "$outside"

((free > extra + margin)) || die "not enough room: need $(((extra + margin) / 1024)) MiB more, have $((free / 1024)) MiB"
read -rp $'\nType yes to go on: ' answer
[ "$answer" = yes ] || die "nothing done"

sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" "$REBUILD"
mkdir -p "$REBUILD"/{dumps/"$stamp",volumes,etc,tailscale,inventory}
sudo mkdir -p "$REBUILD/home" "$TARGET/data"
echo "$(id -u) $(id -g) $(id -un)" >"$REBUILD/ids"
docker pull -q "$TAR_IMAGE" >/dev/null || docker image inspect "$TAR_IMAGE" >/dev/null || die "cannot get $TAR_IMAGE"

# ---- database dumps (before anything stops) -----------------------------------------------
say "Dumping databases"
dumps="$REBUILD/dumps/$stamp"
backup_dir=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/backups"}}{{.Source}}{{end}}{{end}}' postgres)
[ -n "$backup_dir" ] || die "the postgres container has no /backups mount"
marker="$dumps/.started"; touch "$marker"
"$here/../../docker/postgres/backup.sh"
mapfile -t new < <(sudo find "$backup_dir" -maxdepth 1 -type f -newer "$marker" \( -name '*.dump' -o -name 'globals-*.sql' \))
printf '%s\n' "${new[@]}" | grep -q '\.dump$' || die "no new dumps in $backup_dir"
printf '%s\n' "${new[@]}" | grep -q '/globals-' || die "no new globals file in $backup_dir"
for f in "${new[@]}"; do
  sudo test -s "$f" || die "empty dump: $f"
  [[ "$f" != *.dump ]] || docker exec postgres pg_restore --list "/backups/${f##*/}" >/dev/null || die "broken dump: $f"
  sudo cp "$f" "$dumps/"
done
immich="$dumps/immich-all.sql.gz"
docker exec immich_postgres sh -c 'pg_dumpall --clean --if-exists -U "${POSTGRES_USER:-postgres}"' | gzip >"$immich"
gzip -t "$immich" || die "broken Immich dump"
[ "$(gzip -dc "$immich" | grep -c 'PostgreSQL database cluster dump complete')" -ge 1 ] || die "Immich dump is incomplete"
echo "${#new[@]} Postgres files and the Immich dump are fine"

# ---- inventory ----------------------------------------------------------------------------
say "Writing the inventory"   # before the stop, so it shows what was running
inv() { local name=$1; shift; "$@" >"$REBUILD/inventory/$name.txt" 2>&1 || true; }
inv containers docker ps -a
inv networks sh -c 'docker network inspect $(docker network ls -q)'
inv volumes docker volume ls
inv images docker images --digests
inv lsblk lsblk -f
inv fstab cat /etc/fstab
inv id id
inv tailscale-ip tailscale ip
inv ip-addr ip addr
inv wifi sh -c "nmcli -t -f active,ssid dev wifi | awk -F: '\$1==\"yes\"{print \$2}'"
if command -v rpm >/dev/null; then inv packages sh -c 'rpm -qa | sort'; else inv packages dpkg -l; fi

# ---- stop (--final only) ------------------------------------------------------------------
if ((final)); then
  say "Stopping stacks"
  mapfile -t order < <(grep -vE '^\s*(#|$)' "$here/stacks.txt" | tac)
  ps=$(docker ps --format '{{.ID}} {{.Label "com.docker.compose.project"}}')
  # anything this repo does not know about goes first
  mapfile -t unknown < <(awk -v known=" ${order[*]} " 'NF == 1 || !index(known, " " $2 " ") {print $1}' <<<"$ps")
  if [ -f "$record" ]; then   # keep only what an earlier, unfinished run stopped and is still stopped
    awk 'NR == FNR { down[$1]; next } $1 in down' <(docker ps -q --filter status=exited) "$record" >"$record.new"
    mv "$record.new" "$record"
  fi
  stop() {
    (($#)) || return 0
    local id   # written down before the stop, so --start works however far this run gets
    for id in "$@"; do awk -v i="$id" '$1 == i' <<<"$ps"; done >>"$record"
    stopping=1
    docker stop "$@" >/dev/null
  }
  stop "${unknown[@]}"
  for project in "${order[@]}"; do
    # docker ps lists newest first; oldest first puts gluetun before the containers that need it
    mapfile -t ids < <(awk -v p="$project" '$2 == p {print $1}' <<<"$ps" | tac)
    ((${#ids[@]} == 0)) || echo "  $project"
    stop "${ids[@]}"
  done
fi

# ---- copy ---------------------------------------------------------------------------------
# -R with /./ keeps the path after the dot; --delete + --backup-dir mirrors without losing anything.
copy() {  # copy <label> <destination> <source>...
  local label=$1 dest=$2 rc=0
  shift 2
  sudo rsync -aHAXR --numeric-ids --delete --filter='-x security.selinux' \
    --backup --backup-dir="$old/$label" "$@" "$dest/" || rc=$?
  # 24 = a file vanished while copying: normal while apps run, not after they stopped
  ((rc == 0 || (rc == 24 && !final))) || die "rsync of $label failed ($rc)"
}
say "Copying home"
sources=()
for item in "${home_items[@]}"; do sources+=("$HOME/./$item"); done
copy home "$REBUILD/home" "${sources[@]}"
say "Copying ~/data"
copy data "$TARGET/data" "$HOME/data/./"

say "Copying /etc files"
etc=()
for f in /etc/./systemd/system /etc/./fail2ban/jail.d /etc/./fail2ban/filter.d/vaultwarden*.conf \
  /etc/./firewalld /etc/./crontab /etc/./cron.d /etc/./NetworkManager/system-connections \
  /etc/./ssh/ssh_host_* /usr/local/sbin/./docker-user-firewall.sh /var/spool/./cron; do
  sudo test -e "$f" && etc+=("$f")
done
((${#etc[@]})) && copy etc "$REBUILD/etc" "${etc[@]}"

state=/var/lib/tailscale/tailscaled.state
if sudo test -s "$state"; then
  copy tailscale "$REBUILD/tailscale" "/var/lib/tailscale/./tailscaled.state"
  sudo grep -q '_machinekey' "$state" ||
    echo "WARNING: the Tailscale state looks encrypted (TPM): it will not work on a fresh install. Run 'tailscale up' there instead."
else
  echo "WARNING: no $state: the new box will need 'tailscale up'"
fi

# ---- named volumes ------------------------------------------------------------------------
say "Exporting named volumes"
: >"$REBUILD/volumes/volumes.tsv"
supersede() {  # move an earlier output out of the way instead of overwriting it
  sudo test -e "$1" || return 0
  sudo mkdir -p "$old/$2" && sudo mv "$1" "$old/$2/"
}
for v in "${volumes[@]}"; do
  echo "  $v"
  rc=0
  docker run --rm --network none --security-opt label=disable -v "$v:/v:ro" -v "$REBUILD/volumes:/out" \
    "$TAR_IMAGE" tar -C /v -cf "/out/$v.tar.new" . || rc=$?
  if ((rc)); then
    ((final)) && die "export of volume $v failed"
    echo "WARNING: $v changed while it was read; the --final run gets a clean copy"
  fi
  supersede "$REBUILD/volumes/$v.tar" volumes
  sudo mv "$REBUILD/volumes/$v.tar.new" "$REBUILD/volumes/$v.tar"
  docker volume inspect -f '{{.Name}}	{{index .Labels "com.docker.compose.project"}}	{{index .Labels "com.docker.compose.volume"}}' "$v" |
    sed 's/<no value>//g' >>"$REBUILD/volumes/volumes.tsv"
done
for t in "$REBUILD"/volumes/*.tar; do   # volumes that no longer exist
  [ -e "$t" ] || continue
  name="${t##*/}"; name="${name%.tar}"
  printf '%s\n' "${volumes[@]}" | grep -qxF "$name" || supersede "$t" volumes
done

# ---- essentials ---------------------------------------------------------------------------
say "Encrypting the essentials (type a passphrase twice; keep it in your password manager and on paper)"
essentials="$REBUILD/essentials-$(date +%F).tar.age"
exclude=()
hadb="$REBUILD/home/volumes/homeassistant/home-assistant_v2.db"
if sudo test -f "$hadb" && (($(sudo stat -c %s "$hadb") > 200 * 1024 * 1024)); then
  exclude+=(--exclude='home-assistant_v2.db*')
fi
paths=()
for p in "dumps/$stamp" home/volumes/vaultwarden home/volumes/authentik home/volumes/homeassistant \
  home/volumes/livesync-bridge home/vault tailscale etc/ssh; do
  sudo test -e "$REBUILD/$p" && paths+=("$p")
done
encrypt() {
  (cd "$REBUILD" && {
    sudo find home/homelab -type f \( -name '.env' -o -name '*.env' \) -print0
    printf '%s\0' "${paths[@]}"
  } | sudo tar "${exclude[@]}" --null -T - -czf - | age -p -o "$essentials.new")
}
encrypt || { echo "Try the passphrase again."; rm -f "$essentials.new"; encrypt; } || die "could not write essentials"
supersede "$essentials" essentials
mv "$essentials.new" "$essentials"
echo "$essentials  $(du -h "$essentials" | cut -f1)"
echo "Copy it off the box (to the Mac and Google Drive)."

say "Writing the MANIFEST (reads every file that isn't media)"
sudo python3 "$here/manifest.py" make "$TARGET"
sync
done_ok=1

say "Done. Check it with: $0 --verify"
if ((final)); then
  echo 'Stacks left stopped. Run `scripts/rebuild/backup.sh --start` to bring them back if you'"'"'re not reinstalling now.'
fi
