#!/usr/bin/env python3
"""Self-check for check_caddy_aliases.py on fake files: python3 scripts/test_check_caddy_aliases.py"""
import tempfile
from pathlib import Path

from check_caddy_aliases import problems

CADDYFILE = """
*.{$HOME_DOMAIN} {
	@a host a.{$HOME_DOMAIN}
	@two host b.{$HOME_DOMAIN} c-d.{$HOME_DOMAIN}
	# @old host old.{$HOME_DOMAIN}
}
yeti.{$YETI_DOMAIN} {
}
e.{$HOME_DOMAIN} {
}
"""


def run(*aliases):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "Caddyfile").write_text(CADDYFILE)
        lines = "".join(f"          - {alias}\n" for alias in aliases)
        (root / "compose.yaml").write_text(
            "services:\n  caddy:\n    networks:\n      homelab:\n        aliases:\n" + lines)
        return problems(root)


good = [f"{name}.${{HOME_DOMAIN}}" for name in ("a", "b", "c-d", "e")]
assert run(*good) == [], run(*good)
assert run(*good[1:]) == ["no alias in compose.yaml: a.${HOME_DOMAIN}"], run(*good[1:])
assert run(*good, "old.${HOME_DOMAIN}") == ["not in the Caddyfile: old.${HOME_DOMAIN}"]
assert run(*good, "yeti.example.com") == ["not in the Caddyfile: yeti.example.com"]
print("ok")
