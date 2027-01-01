#!/bin/bash
# Gets a stack's missing images before "compose up": pulls with retries and a time limit (a slow or
# reset download used to hang the whole run), builds the ones that are built here. Images already on
# the box are left alone. Prints "pulled" or "built" when it did something.
#   pull-images.sh <stack folder>
set -uo pipefail
cd "$1" || exit 1
stack=$(basename "$1")
attempts=3
limit=${PULL_TIMEOUT:-900}   # seconds per attempt

# lines of "pull <image>" or "build <service>" for what is not on the box
missing() {
  local config kind name image
  config=$(docker compose config --format json) || return 1
  python3 -c '
import json, sys
config = json.load(sys.stdin)
for service, s in config["services"].items():
    image = s.get("image") or "{}-{}".format(config["name"], service)
    print("build" if "build" in s else "pull", service if "build" in s else image, image)
' <<<"$config" | while read -r kind name image; do
    docker image inspect "$image" >/dev/null 2>&1 || echo "$kind $name"
  done
}

wanted=$(missing) || { echo "FAILED: stack $stack: cannot read its compose file" >&2; exit 1; }
if grep -q '^pull ' <<<"$wanted"; then
  # to a file: $(...) would wait for any child of "docker compose" that outlives the time limit
  log=$(mktemp)
  trap 'rm -f "$log"' EXIT
  for ((try = 1; ; try++)); do
    timeout -k 30 "$limit" docker compose pull --quiet --policy missing --ignore-buildable >"$log" 2>&1 && break
    echo "attempt $try of $attempts to pull $stack failed" >&2
    if ((try == attempts)); then
      tail -n 5 "$log" >&2
      echo "FAILED: stack $stack: not pulled after $attempts attempts: $(missing | sed -n 's/^pull //p' | sort -u | paste -sd' ' -)" >&2
      exit 1
    fi
    sleep "${PULL_WAIT:-10}"
  done
  echo pulled
fi
# built before "up", which would first try to pull them and warn "pull access denied"
services=$(sed -n 's/^build //p' <<<"$wanted")
if [ -n "$services" ]; then
  # shellcheck disable=SC2086
  docker compose build --quiet $services || { echo "FAILED: stack $stack: could not build: $services" >&2; exit 1; }
  echo built
fi
