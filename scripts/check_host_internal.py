#!/usr/bin/env python3
"""Fails if a container is told to use host.docker.internal:<port> for a port published by a container
on one of its own networks. That traffic skips Docker's NAT and meets ufw, so it times out; use
<container name>:<port inside the container>. Needs PyYAML.
"""
import re
import sys
from pathlib import Path

import yaml

from check_backup_plan import env_example, expand

ROOT = Path(__file__).resolve().parent.parent / "docker"
HOST = "host.docker.internal"


def load(root):
    """{stack: compose} for every stack."""
    return {p.parent.name: yaml.safe_load(p.read_text()) for p in sorted(root.glob("*/compose.yaml"))}


def networks(stack, compose, name):
    """The networks a service is on, by the names Docker gives them."""
    service = compose["services"][name]
    mode = service.get("network_mode", "")
    if mode.startswith("service:"):
        return networks(stack, compose, mode.split(":", 1)[1])
    declared = compose.get("networks") or {}
    found = set()
    for key in service.get("networks") or ([] if mode else ["default"]):
        settings = declared.get(key) or {}
        own = key if settings.get("external") else f"{compose.get('name', stack)}_{key}"
        found.add(settings.get("name", own))
    return found


def ports(service, env):
    """(host address, host port, container port) for each published port."""
    for port in service.get("ports") or []:
        if isinstance(port, dict):
            if "published" in port:
                yield port.get("host_ip", ""), int(port["published"]), int(port["target"])
            continue
        if not isinstance(port, str):   # YAML reads an unquoted 22:22 as a number
            raise ValueError(f"quote this port: {port}")
        parts = expand(port, env).split("/")[0].rsplit(":", 2)
        if len(parts) > 1:
            yield ":".join(parts[:-2]), int(parts[-2]), int(parts[-1])


def problems(root=ROOT):
    stacks = load(root)
    published = {}   # host port -> [(networks, "name:container port")]
    for stack, compose in stacks.items():
        for name, service in compose["services"].items():
            for _, outside, inside in ports(service, env_example(stack, root)):
                address = f"{service.get('container_name', name)}:{inside}"
                published.setdefault(outside, []).append((networks(stack, compose, name), address))
    for stack, compose in stacks.items():
        services = compose["services"]
        # who can use the name at all: services that map it, else (a mistake anyway) every one
        callers = [n for n, s in services.items() if any(HOST in str(h) for h in s.get("extra_hosts") or [])]
        mine = set().union(*(networks(stack, compose, n) for n in callers or services))
        env = env_example(stack, root)
        for path in sorted((root / stack).rglob("*")):
            secret = path.name.endswith(".env") and "example" not in path.name
            if not path.is_file() or secret:
                continue
            try:
                lines = path.read_text().splitlines()
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(lines, 1):
                line = re.sub(r"(^|\s)(#|//).*", "", line)
                for port in re.findall(rf"{re.escape(HOST)}:(\{{args|\d+|\$\{{[^}}]+\}})", line):
                    where = f"{path.relative_to(root).as_posix()}:{number}"
                    if port == "{args":
                        yield f"{where}: {HOST}:{{args...}} can't be checked: pass the whole address in"
                        continue
                    for nets, address in published.get(int(expand(port, env)), []):
                        if nets & mine:
                            yield f"{where}: {HOST}:{expand(port, env)} is on the same network: use {address}"


def main():
    found = list(problems())
    print("\n".join(found) or "host.docker.internal: ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
