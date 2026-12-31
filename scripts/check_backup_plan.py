#!/usr/bin/env python3
"""Fails if a host folder that a compose file mounts is neither in a Backrest plan nor
listed as excluded (docker/backrest/plans.yml), or if Backrest can't see a planned folder.

Needs PyYAML.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "docker"
VAR = re.compile(r"\$\{(\w+)(?::?[-?]((?:[^{}]|\$\{\w+\})*))?\}")


def env_example(stack, root=ROOT):
    path = root / stack / ".env.example"
    lines = path.read_text().splitlines() if path.exists() else []
    return dict(line.split("=", 1) for line in lines if re.match(r"^\w+=", line))


def expand(value, env):
    """Compose interpolation, with HOME written as ~. The .env.example wins over a default."""
    def one(match):
        name, default = match.groups()
        if name == "HOME":
            return "~"
        if env.get(name):
            return expand(env[name], {})
        if match[0].startswith((f"${{{name}:?", f"${{{name}?")) or default is None:
            return match[0]
        return default
    previous = None
    while previous != value:
        previous, value = value, VAR.sub(one, value)
    return value


def sources(stack, compose):
    """Host folders (or files) bind-mounted by any service. Repo-relative ones are in ~/homelab."""
    env = env_example(stack)
    for service in compose["services"].values():
        for volume in service.get("volumes") or []:
            if isinstance(volume, dict):
                if volume.get("type") != "bind":
                    continue
                source = volume["source"]
            else:
                source = re.split(r":(?![-?])", volume)[0]
            source = expand(source, env)
            if source.startswith("."):
                source = f"~/homelab/docker/{stack}/{source.removeprefix('./')}".rstrip("/.")
            if source.startswith(("/", "~", "$")):
                yield source.rstrip("/") or "/"


def within(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def covered(path, plans):
    skipped = plans["excludes"]
    if any(within(path, folder) for folder in skipped):
        return True
    if any(within(path, folder) for plan in plans["plans"].values() for folder in plan["paths"]):
        return True
    return any(within(path, e[:-3]) if e.endswith("/**") else path == e
               for e in plans["excluded_folders"])


def named_volumes():
    """Every named volume the compose files declare, by the name Docker gives it."""
    for file in sorted(ROOT.glob("*/compose.yaml")):
        compose = yaml.safe_load(file.read_text())
        project = compose.get("name", file.parent.name)
        for key, settings in (compose.get("volumes") or {}).items():
            if not (settings or {}).get("external"):
                yield (settings or {}).get("name", f"{project}_{key}")


def main():
    plans = yaml.safe_load((ROOT / "backrest" / "plans.yml").read_text())
    found = []
    for file in sorted(ROOT.glob("*/compose.yaml")):
        stack = file.parent.name
        for source in sorted(set(sources(stack, yaml.safe_load(file.read_text())))):
            if not covered(source, plans):
                found.append(f"{stack}: {source} is in no Backrest plan and not excluded (docker/backrest/plans.yml)")
    mounted = set(sources("backrest", yaml.safe_load((ROOT / "backrest" / "compose.yaml").read_text())))
    for name, plan in plans["plans"].items():
        for folder in plan["paths"]:
            if not any(within(folder, m) for m in mounted):
                found.append(f"plan {name}: {folder} is not mounted into the backrest container")
    script = (ROOT.parent / "host" / "nightly-copies" / "export-volumes.sh").read_text()
    for name in sorted(set(re.findall(r'^\s*\[([\w.-]+)\]="', script, re.M)) - set(named_volumes())):
        found.append(f"export-volumes.sh excludes {name}, which no compose file declares")
    print("\n".join(found) or "backup plans: ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
