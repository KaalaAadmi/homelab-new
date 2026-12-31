#!/bin/bash
# Test of optional-missing.sh on fake stacks: bash ansible/roles/stacks/files/test-optional-missing.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$here/../../../.."
fail() { echo "FAIL: $*" >&2; exit 1; }
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
export HOME="$t"
missing() { bash "$here/optional-missing.sh" "$t/$1"; }

# the real compose files of the three optional stacks, with nothing on the box
for s in shotlisted wardrobe twogether-ai; do
  mkdir -p "$t/$s"; cp "$repo/docker/$s/compose.yaml" "$repo/docker/$s/.env.example" "$t/$s/"
done
[ "$(missing wardrobe)" = "$t/projects/wardrobe-engine $t/wardrobe/.env" ] || fail "wardrobe: $(missing wardrobe)"
[ "$(missing shotlisted)" = "$t/projects/shot-listed $t/shotlisted/.env" ] || fail "shotlisted: $(missing shotlisted)"
[ "$(missing twogether-ai)" = "$t/projects/twogether/tools/ai-worker $t/twogether-ai/.env" ] || fail "twogether: $(missing twogether-ai)"
mkdir -p "$t/projects/twogether/tools/ai-worker"; : >"$t/twogether-ai/.env"
[ -z "$(missing twogether-ai)" ] || fail "nothing is missing"
# a *_SRC in .env moves the source
echo 'WARDROBE_SRC=${HOME}/elsewhere' >"$t/wardrobe/.env"; mkdir -p "$t/projects/wardrobe-engine"
[ "$(missing wardrobe)" = "$t/elsewhere" ] || fail "override: $(missing wardrobe)"
# every other stack stays required: nothing printed, so the usual checks stop the run
mkdir -p "$t/other"; printf 'services:\n  a:\n    build: ../../apps/a\n' >"$t/other/compose.yaml"; : >"$t/other/.env.example"
[ -z "$(missing other)" ] || fail "a stack that builds from the repo is not optional"
# and every stack that builds from ~/projects is one this script recognises
for f in "$repo"/docker/*/compose.yaml; do
  grep -q '/projects/' <(grep -E '^ +(context|build):' "$f") || continue
  s=$(basename "$(dirname "$f")")
  [[ " shotlisted wardrobe twogether-ai " == *" $s "* ]] || fail "add $s to this test"
done
echo "ALL PASSED"
