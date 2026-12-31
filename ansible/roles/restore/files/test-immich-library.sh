#!/bin/bash
# Test of immich-library.sh on fake folders. Linux, as root (it checks owners):
#   sudo ansible/roles/restore/files/test-immich-library.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
src="$t/data/immich" dest="$t/home/immich" keep="$t/backups/immich-library"
run() { MARK="$t/mark" MARGIN_BYTES="${margin:-1000}" "$here/immich-library.sh" "$src" "$dest" "$keep"; }
mkdir -p "$src"/{library,upload,profile,thumbs,backups} "$t/home"
echo abc >"$src/upload/a photo.jpg"
head -c 100000 /dev/urandom >"$src/library/big"
echo t >"$src/thumbs/.immich"
chown -R 1234:1234 "$src"
untouched() { [ ! -e "$dest" ] && [ ! -e "$keep" ] && [ ! -e "$t/mark.started" ] && [ -f "$src/library/big" ]; }

margin=999999999999999 run >"$t/log" 2>&1 && fail "ran without room"
grep -qE 'needs [0-9]+ bytes.*has [0-9]+' "$t/log" || { cat "$t/log"; fail "the message lacks a size"; }
untouched || fail "something changed without room"
pass "not enough room: both sizes, nothing changed"

mkdir "$t/bin"
printf '#!/bin/sh\n%s "$@" && rm "%s/library/big"\n' "$(command -v rsync)" "$dest" >"$t/bin/rsync"
chmod +x "$t/bin/rsync"
PATH="$t/bin:$PATH" run >"$t/log" 2>&1 && fail "a short copy passed"
[ -d "$src" ] && [ ! -e "$keep" ] && [ ! -e "$t/mark.done" ] || fail "moved after a short copy"
pass "counts differ: stops, the source stays"

run | grep -qx copied || fail "the run after an interrupted one"
[ "$(cat "$dest/upload/a photo.jpg")" = abc ] && cmp -s "$dest/library/big" "$keep/library/big" || fail "content"
[ "$(stat -c '%u:%g' "$dest" "$dest/upload/a photo.jpg" | sort -u)" = 1234:1234 ] || fail "owners"
[ ! -e "$src" ] && [ -f "$keep/thumbs/.immich" ] || fail "the old library was not moved"
pass "copied with owners, the old library moved to the second copy"

echo later >"$dest/upload/later.jpg"
[ -z "$(run)" ] || fail "the second run did something"
[ ! -e "$keep/upload/later.jpg" ] && [ -f "$dest/upload/later.jpg" ] || fail "the second run changed files"
pass "second run: nothing"

rm "$t"/mark.*
run >"$t/log" 2>&1 && fail "wrote over a library"
grep -q 'not empty' "$t/log" || fail "wrong refusal"
pass "a library that is already there is not written over"

rm -rf "$dest"
run | grep -qx copied || fail "from the second copy"
[ -f "$keep/library/big" ] && cmp -s "$dest/library/big" "$keep/library/big" || fail "the second copy was moved or not used"
pass "system disk lost after the move: copied back from the second copy, which stays"

rm -rf "$dest" "$t"/mark.*
mkdir -p "$src/upload" && echo x >"$src/upload/x"
run >"$t/log" 2>&1 && fail "two libraries"
[ ! -e "$dest" ] && [ -f "$src/upload/x" ] && [ -f "$keep/library/big" ] || fail "changed something"
pass "a library in both places: stops before changing anything"

rm -rf "$src" "$keep"
[ -z "$(run)" ] && [ ! -e "$dest" ] || fail "no library"
pass "no library: nothing to do"
echo ALL PASSED
