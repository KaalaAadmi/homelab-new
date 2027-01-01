#!/usr/bin/env python3
"""Self-check for env-missing.py, on a throwaway folder of fake files: python3 scripts/test_env_missing.py"""
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "env-missing.py"


def run(files):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        done = subprocess.run([sys.executable, SCRIPT, tmp], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr


code, out = run({"a/.env.example": "ONE=\n# OFF=\nTWO=x\n", "a/.env": "ONE=fake-secret-1\nTWO=\n"})
assert code == 0 and out.strip() == ".env files: ok", (code, out)

code, out = run({
    "a/.env.example": "ONE=\nTWO=example-value\n",
    "a/.env": "TWO=fake-secret-2\n",
    "a/omni.env.example": "THREE=\n",
    "b/.importer.env.example": "FOUR=\n",
})
assert code == 1, (code, out)
assert "a/.env: missing ONE" in out, out
assert "a/omni.env: no such file" in out, out
assert "b/.importer.env: no such file" in out, out
assert "TWO" not in out, out
assert "fake-secret" not in out and "example-value" not in out, "values printed: " + out
# host names: only this box, localhost, container names and *.home. Key names only, never the host.
box = socket.gethostname().split(".")[0]
compose = """name: firefly
services:
  app:
    container_name: firefly_iii_core
    networks:
      homelab:
        aliases:
          - money
  db:
    image: x
volumes:
  notaservice:
"""
good = [
    f"http://{box}:3001/x", f"http://{box.upper()}.tail-net.ts.net", "http://localhost:3001", "http://127.0.0.1:1",
    "http://[::1]:80", "http://192.168.1.5:80", "http://app:8080", "http://firefly_iii_core", "http://money",
    "http://firefly-db-1:5432", "postgres://u:p@db:5432/x", "https://api.example.com/v1", "http://vault.home",
    "http://host.docker.internal:8095", "http://yeti:8000/v1", "${OTHER}", "",
    "discord://fake-secret-token@123",   # not an address: its "host" is part of the secret
]
files = {"a/compose.yaml": compose, "a/.env": "".join(f"K{n}_URL={v}\n" for n, v in enumerate(good)) +
         "DB_HOST=db\nMAIL_HOST=null\nALLOWED_HOSTS=localhost,app:8080 money\n"}
code, out = run(files)
assert code == 0 and "warning" not in out, out

bad = {
    "PUSH_URL": "http://oldbox:3001/api/push/fake-secret",
    "QUOTED_URL": '"http://oldbox:3001"',
    "DB_URL": "postgres://u:fake-secret/#@x@oldbox:5432/db",
    "NET_URL": "http://oldbox.tail-net.ts.net:1",
    "MDNS_URL": "https://oldbox.local",
    "DB_HOST": "oldbox",
    "REDIS_ADDR": "oldbox:6379",
    "TRUSTED_HOSTS": "localhost oldbox",
}
code, out = run({"a/compose.yaml": compose, "a/omni.env": "".join(f"{k}={v}\n" for k, v in bad.items())})
assert code == 0, (code, out)
for key in bad:
    assert f"warning: a/omni.env: {key} " in out, (key, out)
assert "oldbox" not in out and "fake-secret" not in out, "values printed: " + out
print("ok")
