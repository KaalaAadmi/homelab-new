#!/bin/bash
# Test of pull-images.sh with a fake docker: bash ansible/roles/stacks/files/test-pull-images.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
fail() { echo "FAIL: $*" >&2; exit 1; }
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
mkdir -p "$t/bin" "$t/web"
cat >"$t/bin/docker" <<'SH'
#!/bin/bash
echo "$*" >>"$FAKE/calls"
case "$1 $2" in
  "compose config") echo '{"name":"web","services":{"a":{"image":"nginx:1"},"b":{"image":"local/b","build":{}}}}' ;;
  "image inspect") [ -e "$FAKE/have-${3//\//_}" ] ;;
  "compose pull")
    n=$(($(cat "$FAKE/pulls" 2>/dev/null || echo 0) + 1)); echo $n >"$FAKE/pulls"
    ((n > FAILS)) || { sleep "${HANG:-0}"; echo "connection reset by peer" >&2; exit 1; }
    : >"$FAKE/have-nginx:1" ;;
  "compose build") : >"$FAKE/have-local_b" ;;
esac
SH
# macOS has no timeout(1)
command -v timeout >/dev/null || printf '#!/bin/bash\n[ "$1" != -k ] || shift 2\nexec perl -e "alarm shift; exec @ARGV" "$@"\n' >"$t/bin/timeout"
chmod +x "$t"/bin/*
export FAKE="$t" PATH="$t/bin:$PATH" PULL_WAIT=0
run() { rm -f "$t"/pulls "$t"/calls "$t"/have-*; FAILS=$1 bash "$here/pull-images.sh" "$t/web" 2>&1; }

out=$(run 2) || fail "two failures then success must work: $out"
[ "$(cat "$t/pulls")" = 3 ] && grep -qx pulled <<<"$out" && grep -qx built <<<"$out" || fail "$out"
grep -qx 'compose pull --quiet --policy missing --ignore-buildable' "$t/calls" || fail "pull options"
grep -qx 'compose build --quiet b' "$t/calls" || fail "the local image was not built"
# all there: nothing pulled, nothing built, nothing said
rm "$t/calls"; out=$(FAILS=0 bash "$here/pull-images.sh" "$t/web")
[ -z "$out" ] && ! grep -qE 'compose (pull|build)' "$t/calls" || fail "a second run did something: $out"
out=$(run 9) && fail "three failures must fail"
[ "$(cat "$t/pulls")" = 3 ] || fail "not 3 attempts"
grep -q 'FAILED: stack web: not pulled after 3 attempts: nginx:1' <<<"$out" || fail "$out"
start=$SECONDS
out=$(HANG=30 PULL_TIMEOUT=1 run 9) && fail "a hung pull must fail"
((SECONDS - start < 20)) || fail "the time limit did not apply"
echo "ALL PASSED"
