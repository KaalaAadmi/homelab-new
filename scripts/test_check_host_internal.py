#!/usr/bin/env python3
"""Self-check for check_host_internal.py on fake stacks: python3 scripts/test_check_host_internal.py  (needs PyYAML)"""
import tempfile
from pathlib import Path

from check_host_internal import problems

FILES = {
    "proxy/compose.yaml": """
name: proxy
services:
  caddy:
    extra_hosts: [host.docker.internal:host-gateway]
    volumes: ["./Caddyfile:/etc/caddy/Caddyfile:ro,z"]
    networks: [homelab]
networks: {homelab: {external: true}}
""",
    "proxy/Caddyfile": """(proxy) {
\treverse_proxy host.docker.internal:{args[0]}
}
# a comment: host.docker.internal:9000 is fine here
x {
\timport proxy 8096
\treverse_proxy host.docker.internal:9000
\treverse_proxy authentik-server:9000
\treverse_proxy host.docker.internal:8123
\treverse_proxy host.docker.internal:5001
}
""",
    "auth/compose.yaml": """
name: auth
services:
  server:
    ports: ["${COMPOSE_PORT_HTTP:-9000}:9000"]
    networks: [homelab]
networks: {homelab: {external: true}}
""",
    # its own default network only: host.docker.internal is the right way there
    "books/compose.yaml": "name: books\nservices:\n  kavita:\n    ports: ['5001:5000']\n",
    "ha/compose.yaml": "name: ha\nservices:\n  ha:\n    network_mode: host\n",
    # another stack's default network is not this one's, and a sharer's ports are on the target
    "vpn/compose.yaml": """
name: vpn
services:
  gluetun: {ports: ["8112:8112"], networks: [media]}
  deluge: {network_mode: "service:gluetun"}
  sharer:
    network_mode: service:gluetun
    environment: {URL: "http://host.docker.internal:8112"}
networks: {media: {name: media}}
""",
    "vpn/.env": "URL=http://host.docker.internal:8112\n",   # never read
}

with tempfile.TemporaryDirectory() as tmp:
    for name, text in FILES.items():
        path = Path(tmp, name)
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    found = list(problems(Path(tmp)))

where = sorted(f.split(": ")[0] for f in found)
assert where == ["proxy/Caddyfile:2", "proxy/Caddyfile:7", "vpn/compose.yaml:8"], found
assert any("authentik" not in f and "server:9000" in f for f in found), found   # says what to use instead
# a port passed to a snippet can't be checked, so it is a failure in itself
assert "{args" in found[[f.split(": ")[0] for f in found].index("proxy/Caddyfile:2")]
print("ok")
