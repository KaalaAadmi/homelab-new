#!/usr/bin/env python3
"""Fails if Caddy's aliases on homelab (docker/caddy/compose.yaml) differ from the names the Caddyfile
serves under HOME_DOMAIN. A missing alias times out from containers on homelab. Needs PyYAML.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "docker" / "caddy"


def problems(root=ROOT):
    text = re.sub(r"(^|\s)#.*", "", (root / "Caddyfile").read_text())
    served = {f"{name}.${{HOME_DOMAIN}}" for name in re.findall(r"([\w-]+)\.\{\$HOME_DOMAIN\}", text)}
    service = yaml.safe_load((root / "compose.yaml").read_text())["services"]["caddy"]
    aliases = set(service["networks"]["homelab"].get("aliases") or [])
    return ([f"no alias in compose.yaml: {name}" for name in sorted(served - aliases)]
            + [f"not in the Caddyfile: {name}" for name in sorted(aliases - served)])


def main():
    found = problems()
    print("\n".join(found) or "caddy aliases: ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
