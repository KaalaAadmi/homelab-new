#!/usr/bin/env python3
"""Self-check for env-missing.py, on a throwaway folder of fake files: python3 scripts/test_env_missing.py"""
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
print("ok")
