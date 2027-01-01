#!/usr/bin/env python3
"""Self-check for host/nightly-copies/sqlite-copy.py, on fake databases: python3 scripts/test_sqlite_copy.py"""
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "host" / "nightly-copies" / "sqlite-copy.py"


def make(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("CREATE TABLE t(a)")
    return db


def lock(path):
    """As Music Assistant holds its databases."""
    db = make(path)
    db.execute("PRAGMA locking_mode=exclusive")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("INSERT INTO t VALUES (1)")
    return db


def run(tmp, *named):
    start = time.monotonic()
    done = subprocess.run([sys.executable, SCRIPT, tmp / "out", tmp / "volumes", *named],
                          capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr, time.monotonic() - start


with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    v, named = tmp / "volumes", tmp / "named"
    skipped = [v / "app/cache/a.db", v / "app/.cache/b.db", v / "suwayomi/cache/kcef/Web Data",
               v / "nextcloud/apps/x/vendor/y/z/tests/t.sqlite", named / "cache/c.db",
               named / "custom_apps/x/vendor/tests/t.sqlite"]
    kept = [v / "app/data.db", v / "nextcloud/apps/x/tests/kept.sqlite", v / "app/mycache/kept.db"]
    for path in skipped + kept:
        make(path).close()
    held = [lock(v / "music-assistant/auth.db"), lock(v / "music-assistant/audio_analysis.db"),
            lock(v / "music-assistant/.cache/cache.db")]

    code, out, _ = run(tmp, f"vol={named}")
    assert code == 0, out
    assert "3 databases copied, 0 failed" in out, out
    assert out.count("known locked, left to Backrest: ") == 2, out
    assert not [p for p in (tmp / "out").rglob("*") if p.is_file() and p.name.startswith(("a.", "b.", "c.", "t.", "Web"))], out

    held.append(lock(v / "other/auth.db"))   # same name, another folder: not on the list
    code, out, seconds = run(tmp)
    assert code == 1 and "other/auth.db: " in out and "locked" in out, out
    assert seconds < 20, f"a locked file took {seconds:.0f} s"

    held.pop().close()
    for db in held:
        db.close()
    (v / "music-assistant/auth.db").write_bytes(b"SQLite format 3\0" + b"\xff" * 4000)   # broken, not locked
    code, out, _ = run(tmp)
    assert code == 1 and "music-assistant/auth.db: " in out, "a broken known file must fail: " + out
print("ok")
