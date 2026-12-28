#!/bin/bash
# Exports each Docker named volume to <folder>/<volume>.tar, keeping only the latest, the same way
# scripts/rebuild/backup.sh does.
#   export-volumes.sh <folder>     export
#   export-volumes.sh --list       only print what would be exported
set -euo pipefail
TAR_IMAGE=alpine:3

# Only caches and files an app regenerates belong here, each with its reason.
declare -A EXCLUDED=(
  [immich_model-cache]="Immich's machine-learning models, downloaded again"
  [media_jellydash-cache]="Jellydash's cache"
  [media_jellydash-runtime]="Jellydash's compiled Symfony cache (var/cache)"
  [neohabit_frontend-dist]="the web app's built files, copied out of the image on start"
)

all=$(docker volume ls -q)   # on its own line, so a Docker that doesn't answer is a failure
volumes=()
while read -r v; do
  [[ -z "$v" || "$v" =~ ^[0-9a-f]{64}$ || -n "${EXCLUDED[$v]:-}" ]] || volumes+=("$v")
done <<<"$all"
if [ "${1:-}" = --list ]; then
  ((${#volumes[@]} == 0)) || printf '%s\n' "${volumes[@]}"
  exit
fi

out="${1:?usage: export-volumes.sh <folder>|--list}"
umask 077
mkdir -p "$out"
failed=()
for v in "${volumes[@]}"; do
  ok=0
  for _ in 1 2 3; do   # a file can vanish while a running app's volume is read
    if docker run --rm --network none --security-opt label=disable -v "$v:/v:ro" -v "$out:/out" \
      "$TAR_IMAGE" tar -C /v -cf "/out/$v.tar.new" .; then ok=1; break; fi
    sleep 5
  done
  if ((ok)); then
    chmod 600 "$out/$v.tar.new"
    mv "$out/$v.tar.new" "$out/$v.tar"
    echo "exported $v"
  else
    rm -f "$out/$v.tar.new"   # the last good tar stays
    failed+=("$v")
  fi
done
((${#failed[@]} == 0)) || { echo "FAILED to export: ${failed[*]}" >&2; exit 1; }
