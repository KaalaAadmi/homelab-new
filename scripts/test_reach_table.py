#!/usr/bin/env python3
"""Self-check for reach_table.py: python3 scripts/test_reach_table.py  (needs PyYAML)"""
from pathlib import Path

from reach_table import END, START, rows, table

address = {name: a for _, name, _, a, _ in rows()}
assert address["seerr"] == "seerr:5055"                              # on homelab: name and inside port
assert address["adguardhome"] == "adguardhome:3000"                  # its web port, not DNS
assert address["dozzle"] == "dozzle:8080"                            # unpublished
assert address["jellyfin"] == "host.docker.internal:8096"            # not on homelab
assert address["deluge"] == "host.docker.internal:8112"              # behind gluetun
assert address["llama-swap"] == "host.docker.internal:8099"
assert address["homeassistant"] == "host.docker.internal:8123"       # host network, open in ufw
for name in ("matter-server", "yt-po-token", "postgres", "gluetun", "kuma-socket-proxy", "flaresolverr"):
    assert address[name] == "not reachable from homelab", name
assert [h for _, n, _, _, h in rows() if n == "obsidian-livesync"] == ["/_up"]

readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
assert readme.split(START)[1].split(END)[0].strip() == table(), "README table is stale: see the line above it"
print("ok")
