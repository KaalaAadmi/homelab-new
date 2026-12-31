#!/bin/bash
# Moves Immich's library to the system disk after a restore, keeping a second copy on the data disk.
#   immich-library.sh <where backup.sh left it> <new home> <second copy>
# Prints "copied" when it did. Never deletes anything. MARK records progress, so a run that was
# interrupted carries on and a finished one does nothing.
set -euo pipefail
src="$1" dest="$2" keep="$3"
mark="${MARK:-/var/lib/homelab-restore/immich}"
margin="${MARGIN_BYTES:-$((100 * 1000 * 1000 * 1000))}"
die() { echo "$*" >&2; exit 1; }
filled() { [ -n "$(ls -A "$1" 2>/dev/null)" ]; }
# "files bytes" of a tree
count() { find "$1" -type f -printf '%s\n' | awk '{ n++; b += $1 } END { printf "%d %.0f\n", n, b }'; }

[ ! -e "$mark.done" ] || exit 0
if filled "$src"; then
  from="$src"
  ! filled "$keep" || die "both $src and $keep hold a library: move one away first"
elif filled "$keep"; then
  from="$keep"   # already moved once, and the system disk was set up again since
else
  exit 0
fi
[ -e "$mark.started" ] || ! filled "$dest" || die "$dest is not empty and no copy was started: move it away first"

read -r _ need < <(count "$from")
have_already=0
[ ! -d "$dest" ] || read -r _ have_already < <(count "$dest")
free=$(df -B1 --output=avail "$(dirname "$dest")" | tail -n1 | tr -d ' ')
((need - have_already + margin <= free)) ||
  die "not enough room: the library needs $need bytes plus $margin spare, $(dirname "$dest") has $free bytes free"

mkdir -p "$(dirname "$mark")"
touch "$mark.started"
rsync -aHAX --numeric-ids --filter='-x security.selinux' "$from/" "$dest/"
[ "$(count "$from")" = "$(count "$dest")" ] ||
  die "the copy differs (files bytes): $from has $(count "$from"), $dest has $(count "$dest"). Nothing was moved."
if [ "$from" = "$src" ]; then
  mkdir -p "$(dirname "$keep")"
  # across filesystems mv would copy and delete instead of renaming
  [ "$(stat -c %d "$src")" = "$(stat -c %d "$(dirname "$keep")")" ] || die "$src and $keep are on different disks"
  mv -T "$src" "$keep"
fi
touch "$mark.done"
echo copied
