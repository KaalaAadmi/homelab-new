#!/usr/bin/env python3
"""One row per container: the address a container on homelab uses to reach it. Needs PyYAML.

    python3 scripts/reach_table.py             print the table
    python3 scripts/reach_table.py --readme    write it into README.md
"""
import re
import sys
from pathlib import Path

from check_backup_plan import env_example
from check_host_internal import HOST, ROOT, load, networks, ports

README = ROOT.parent / "README.md"
START, END = "<!-- reach_table: start -->", "<!-- reach_table: end -->"
UNREACHABLE = "not reachable from homelab"
# Ports no compose file or Caddyfile says. None: nothing of its own to call.
PORTS = {
    "arr-readonly": 8080, "node-exporter": 9100, "wardrobe-engine": 8000,
    "deluge": 8112, "prowlarr": 9696, "suwayomi": 4567, "gluetun": None,    # published on gluetun
    "homeassistant": 8123, "music-assistant": 8095, "esphome": 6052,        # host network, open in ufw
}


def rows(root=ROOT):
    caddyfile = (root / "caddy" / "Caddyfile").read_text()
    caddy = {name: int(port) for name, port in re.findall(r"\s([a-z][\w-]*):(\d+)\b", caddyfile)}
    for stack, compose in load(root).items():
        env = env_example(stack, root)
        for key, service in compose["services"].items():
            name = service.get("container_name", f"{compose.get('name', stack)}-{key}-1")
            mode = service.get("network_mode", "")
            owner = compose["services"][mode.split(":", 1)[1]] if mode.startswith("service:") else service
            published = [p for p in ports(owner, env)]
            first = published[0][2] if published and owner is service else None   # gluetun's aren't a sharer's
            port = PORTS[name] if name in PORTS else caddy.get(name, first)
            nets = networks(stack, compose, key)
            address = UNREACHABLE
            if mode == "host":
                if name in PORTS:
                    address = f"{HOST}:{port}"
            elif port and "homelab" in nets:
                address = f"{owner.get('container_name', name)}:{port}"
            elif port:
                for bound, outside, inside in published:
                    if inside == port and not bound.startswith("127."):
                        address = f"{HOST}:{outside}"
            check = str((service.get("healthcheck") or {}).get("test", ""))
            health = re.search(r"(?:localhost|127\.0\.0\.1):\d+(/[\w./-]*)", check)
            yield stack, name, "host" if mode == "host" else ", ".join(sorted(nets)), address, health[1] if health else ""


def table(root=ROOT):
    lines = ["| Stack | Container | Networks | From `homelab` | Health path |", "|---|---|---|---|---|"]
    for stack, name, nets, address, health in rows(root):
        shown = address if address == UNREACHABLE else f"`{address}`"
        lines.append(f"| {stack} | {name} | {nets} | {shown} | {f'`{health}`' if health else ''} |")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1:] == ["--readme"]:
        before, rest = README.read_text().split(START)
        README.write_text(f"{before}{START}\n{table()}\n{END}{rest.split(END)[1]}")
    else:
        print(table())
