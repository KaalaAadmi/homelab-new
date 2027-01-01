#!/usr/bin/env python3
"""Lists what is missing from the .env files: for every *.env.example under docker/, the .env that
doesn't exist, and each key of the example that the .env lacks. Also warns (without failing) about a
.env address whose host is not this box, localhost, an IP, a container name, a *.home name or a public
domain: an old hostname. Prints key names, never values.

    python3 scripts/env-missing.py          # exit 1 if anything is missing
"""
import re
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "docker"


# Only schemes whose host is a machine: in discord://, tgram:// and the like it is part of a secret
URL = re.compile(r"\b(?:https?|postgres(?:ql)?|rediss?|mysql|mongodb|mqtts?|amqps?|wss?|tcp|smtps?)(?:\+\w+)?://([^\s,\"']*)", re.I)
HOST = re.compile(r"([A-Za-z0-9_.-]+)(?::\d+)?(?=[/?#]|$)")
HOST_KEY = re.compile(r"(_HOSTS?|_HOSTNAME|_ADDR|_ADDRESS|_SERVER)$")
OUTSIDE = {"yeti", "host.docker.internal"}   # YETI's container comes from its own repo


def container_names(root):
    names = set(OUTSIDE)
    for path in root.rglob("compose.yaml"):
        text = path.read_text()
        project = re.search(r"^name:\s*([\w.-]+)", text, re.M)
        project = project.group(1) if project else path.parent.name
        services = re.search(r"^services:\s*\n((?:(?:[ \t#].*)?\n)*)", text + "\n", re.M)
        for service in re.findall(r"^  ([\w.-]+):", services.group(1) if services else "", re.M):
            names |= {service, f"{project}-{service}-1"}
        names |= set(re.findall(r"^\s*container_name:\s*([\w.-]+)", text, re.M))
        for block in re.findall(r"^\s*aliases:\s*\n((?:\s*(?:-.*|#.*)\n)+)", text, re.M):
            names |= set(re.findall(r"^\s*-\s*([\w.-]+)", block, re.M))
    return {name.lower() for name in names}


def hosts(key, value):
    """The host names a setting points at."""
    value = value.strip().strip("\"'")
    # after the last @, so that no piece of a password is taken for the host
    found = [HOST.match(rest.rsplit("@", 1)[-1]) for rest in URL.findall(value)]
    if "://" not in value and HOST_KEY.search(key):
        found += [HOST.fullmatch(part) for part in re.split(r"[,\s]+", value)]
    return [match.group(1).lower().rstrip(".") for match in found if match]


def wrong_host(host, box, names):
    if host.endswith((".ts.net", ".local")):
        return host.split(".")[0] != box
    return "." not in host and not host.isdigit() and host not in names | {box, "localhost", "null"}   # "null": Firefly's unset


def old_hosts(root):
    box = socket.gethostname().split(".")[0].lower()   # the playbook sets it from the inventory
    names = container_names(root)
    for env in sorted(root.rglob("*.env")):
        for key, value in re.findall(r"^([A-Za-z_]\w*)=(.*)$", env.read_text(), re.M):
            if any(wrong_host(host, box, names) for host in hosts(key, value)):
                yield (f"warning: {env.relative_to(root)}: {key} points at a host name that is not this box. "
                       "Use localhost in scripts on the box, the container's name inside Docker, or a *.home name.")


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
    for warning in old_hosts(root):
        print(warning)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
