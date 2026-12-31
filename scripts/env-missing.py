#!/usr/bin/env python3
"""Lists what is missing from the .env files: for every *.env.example under docker/, the .env that
doesn't exist, and each key of the example that the .env lacks. Prints key names, never values.

    python3 scripts/env-missing.py          # exit 1 if anything is missing
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "docker"


def keys(path):
    return re.findall(r"^([A-Za-z_]\w*)=", path.read_text(), re.M)


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    found = []
    for example in sorted(root.rglob("*.env.example")):
        env = example.with_name(example.name.removesuffix(".example"))
        name = env.relative_to(root)
        if not env.exists():
            found.append(f"{name}: no such file")
            continue
        have = set(keys(env))
        found += [f"{name}: missing {key}" for key in keys(example) if key not in have]
    print("\n".join(found) or ".env files: ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
