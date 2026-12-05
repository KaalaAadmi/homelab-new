#!/bin/bash
# Watches every container on the box. Run every 2 minutes by the systemd timer in the README
# (Uptime Kuma -> "Every container").
#
# A container counts as broken when it should be running but is stopped, crashed, restarting,
# never started ("Created"), or unhealthy. Skipped: restart policy "no" (one-off jobs like
# kan-migrate), health "starting", and names in CONTAINER_CHECK_IGNORE.
#
# With CONTAINERS_DISCORD_WEBHOOK set, it posts to Discord every time the list changes:
#   one message per new failure (after it's been broken on two runs in a row, so a container being
#   recreated during an update doesn't alert), and one when it's back. The Uptime Kuma Push monitor
#   then only answers "is this checker still running?".
# Without the webhook, it reports up/down to the Push monitor instead (one alert per outage).
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
state="${XDG_STATE_HOME:-$HOME/.local/state}/container-check"
mkdir -p "$state"
touch "$state/seen" "$state/alerted"

envval() {  # envval KEY -> value from ./.env, without quotes or spaces
  [[ -f "$here/.env" ]] || return 0
  (grep -E "^$1=" "$here/.env" || true) | tail -n1 | cut -d= -f2- | tr -d '"'"'"' '
}
push_url="$(envval CONTAINERS_PUSH_URL)"; push_url="${push_url%%\?*}"
webhook="$(envval CONTAINERS_DISCORD_WEBHOOK)"
ignore=",$(envval CONTAINER_CHECK_IGNORE),"

push() {  # push up|down "message" -> Uptime Kuma
  [[ -n "$push_url" ]] || return 0
  curl -fsS -m 10 --retry 2 -o /dev/null -G "$push_url" \
    --data-urlencode "status=$1" --data-urlencode "msg=$2" \
    || echo "warning: could not reach Uptime Kuma" >&2
}
discord() {  # discord "text" (container names and states only: safe inside JSON)
  [[ -n "$webhook" ]] || return 0
  curl -fsS -m 10 --retry 2 -o /dev/null -H 'Content-Type: application/json' \
    -d "{\"username\":\"Containers\",\"content\":\"$1\"}" "$webhook" \
    || { echo "warning: could not post to Discord" >&2; return 1; }
}

# ---- what's broken right now: lines of "name state" -----------------------------------------
now="$(mktemp)"; raw="$(mktemp)"; trap 'rm -f "$now" "$raw"' EXIT
total=0
if ids="$(docker ps -aq 2>/dev/null)" && [[ -n "$ids" ]]; then
  while read -r name status health policy; do
    name="${name#/}"
    [[ "$policy" == "no" || -z "$policy" ]] && continue
    [[ "$ignore" == *",$name,"* ]] && continue
    total=$((total + 1))
    if [[ "$status" != "running" ]]; then echo "$name $status"
    elif [[ "$health" == "unhealthy" ]]; then echo "$name unhealthy"
    fi
  done < <(docker inspect --format \
    '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.HostConfig.RestartPolicy.Name}}' \
    $ids 2>/dev/null) > "$raw"
  sort "$raw" > "$now"
else
  echo "docker not-answering" > "$now"
fi
nbad=$(wc -l < "$now")
summary="All $total containers running"
((nbad)) && summary="$nbad not OK: $(awk '{printf "%s%s (%s)", (NR>1?", ":""), $1, $2}' "$now")"
echo "$summary"

# ---- no webhook: plain up/down to Uptime Kuma ------------------------------------------------
if [[ -z "$webhook" ]]; then
  if ((nbad)); then push down "$summary"; else push up "$summary"; fi
  cp "$now" "$state/seen"
  exit 0
fi

# ---- webhook: a message for every change -----------------------------------------------------
names() { awk '{print $1}' "$1" | sort -u; }
# broken on this run and the one before = confirmed
confirmed="$(comm -12 <(names "$now") <(names "$state/seen"))"
alerted="$(names "$state/alerted")"
new="$(comm -23 <(printf '%s\n' "$confirmed" | sed '/^$/d') <(printf '%s\n' "$alerted" | sed '/^$/d'))"
fixed="$(comm -13 <(names "$now") <(printf '%s\n' "$alerted" | sed '/^$/d'))"

ok=1
if [[ -n "$new" ]]; then
  list="$(while read -r n; do grep -m1 "^$n " "$now"; done <<<"$new" | awk '{printf "%s%s (%s)", (NR>1?", ":""), $1, $2}')"
  discord "🔴 **Down:** $list" || ok=0
fi
if [[ -n "$fixed" ]]; then
  list="$(paste -sd, <<<"$fixed" | sed 's/,/, /g')"
  still=""
  ((nbad)) && still="  (still down: $(names "$now" | paste -sd, | sed 's/,/, /g'))"
  discord "🟢 **Back up:** $list$still" || ok=0
fi

cp "$now" "$state/seen"
if ((ok)); then  # only remember what we managed to tell you
  { printf '%s\n' "$alerted" "$new" | sed '/^$/d' | sort -u | comm -23 - <(printf '%s\n' "$fixed" | sed '/^$/d'); } > "$state/alerted.tmp"
  mv "$state/alerted.tmp" "$state/alerted"
fi
push up "$summary"   # the Push monitor = "the checker is alive"