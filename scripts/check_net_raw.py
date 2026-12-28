#!/usr/bin/env python3
"""Fails if a container on homelab, db or yeti-memory can use raw sockets and isn't excused.

YETI's core trusts some callers by address alone, and NET_RAW lets a container fake one
(yeti-assistant: deploy/HOMELAB-CHANGES.md). Needs PyYAML.
"""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "docker"
GUARDED = {"homelab", "db", "yeti-memory"}
# (stack, service): why it keeps NET_RAW
EXCEPTIONS = {
    ("uptime-kuma", "uptime-kuma"): "Ping monitors: its ping binary has the NET_RAW file capability, "
                                    "so without it ping does not even start",
}


def caps(service, key):
    return {str(c).upper().removeprefix("CAP_") for c in service.get(key) or []}


def guarded_networks(compose, name):
    service = compose["services"][name]
    mode = service.get("network_mode", "")
    if mode.startswith("service:"):
        return guarded_networks(compose, mode.split(":", 1)[1])
    declared = compose.get("networks") or {}
    keys = service.get("networks") or ([] if mode else ["default"])
    return {(declared.get(k) or {}).get("name", k) for k in keys} & GUARDED


def problems(stack, compose):
    for name, service in compose["services"].items():
        nets = guarded_networks(compose, name)
        if not nets or (stack, name) in EXCEPTIONS:
            continue
        where = f"{stack}/{name} (on {', '.join(sorted(nets))})"
        if service.get("privileged"):
            yield f"{where}: privileged gives every capability, whatever cap_drop says"
        elif caps(service, "cap_add") & {"NET_RAW", "ALL"}:
            yield f"{where}: cap_add gives NET_RAW back"
        elif not caps(service, "cap_drop") & {"NET_RAW", "ALL"}:
            yield f"{where}: needs cap_drop: [NET_RAW]"


def main():
    found = []
    for path in sorted(ROOT.glob("*/compose.yaml")):
        found += problems(path.parent.name, yaml.safe_load(path.read_text()))
    print("\n".join(found) or "NET_RAW: ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
