#!/usr/bin/env python3
"""Copies every SQLite database with SQLite's online backup, safe while its app writes.

    sqlite-copy.py OUT VOLUMES_DIR [NAME=VOLUME_MOUNTPOINT]...

A database under VOLUMES_DIR/<app>/ goes to OUT/<app>/..., one in a named volume to OUT/<NAME>/...
A copy replaces the last good one only if PRAGMA integrity_check says ok. Exit 1 if any failed.
"""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

MAGIC = b"SQLite format 3\0"   # found by content: several apps' *.db files are not SQLite
LOCKED = "database is locked"
NAMES = (".db", ".sqlite", ".sqlite3", ".vscdb")   # reported when they turn out not to be
# What is not copied. SKIP: folders under VOLUMES_DIR only.
SKIP = {
    "postgres/data",      # raw Postgres: the dumps cover it
    "immich/postgres",    # raw Postgres: the dumps cover it
    "models",             # downloaded again
    "tdarr/logs",         # logs
    "backrest/restore",   # files restored from a backup
    "wardrobe",           # pictures never leave the house, and these copies go to Drive
}
# In every root, named volumes too:
SKIP_DIRS = {
    "cache",    # the app makes it again; includes suwayomi/cache/kcef, Chromium's own profile, as a whole
    ".cache",   # the app makes it again (Music Assistant's cache.db)
}
SKIP_FILES = re.compile(
    r"(^|/)(custom_)?apps/[^/]+/vendor/(.*/)?tests/.*\.sqlite$"   # test data shipped inside Nextcloud's apps
)
# Under VOLUMES_DIR: Music Assistant holds these with PRAGMA locking_mode=exclusive, so no other
# process can read them while it runs. "Locked" is logged, not a failure (Backrest takes the raw
# files); any other problem with them still fails the run.
KNOWN_LOCKED = {"music-assistant/auth.db", "music-assistant/audio_analysis.db"}


def databases(root, skip, errors):
    for top, dirs, files in os.walk(root, onerror=errors.append):
        dirs[:] = [d for d in dirs
                   if d not in SKIP_DIRS and os.path.relpath(os.path.join(top, d), root) not in skip]
        for name in files:
            if name.endswith(".before-restore"):   # set aside by a restore (README), maybe torn
                continue
            path = os.path.join(top, name)
            if SKIP_FILES.search(os.path.relpath(path, root)):
                continue
            try:
                if not stat.S_ISREG(os.lstat(path).st_mode):
                    continue
                with open(path, "rb") as f:
                    head = f.read(len(MAGIC))
            except FileNotFoundError:
                continue
            except OSError as error:
                errors.append(error)
                continue
            if head == MAGIC:
                yield path
            elif head and name.endswith(NAMES):
                print(f"not SQLite, skipped: {path}")


def sqlite(*args):
    return subprocess.run(["sqlite3", *args], capture_output=True, text=True, timeout=900)


def scrub(tmp):
    for leftover in (tmp, f"{tmp}-wal", f"{tmp}-shm", f"{tmp}-journal"):
        Path(leftover).unlink(missing_ok=True)


def copy(source, target, tmp):
    """None when the copy is good, else what went wrong."""
    scrub(tmp)
    info = os.stat(source)
    # mode=rw: never create a database that has just vanished. The read transaction pins one
    # snapshot, or an app that keeps writing would restart the backup for ever.
    done = sqlite(f"file:{quote(source)}?mode=rw", ".timeout 5000", "BEGIN;",
                  "SELECT count(*) FROM sqlite_master;", f".backup '{tmp}'")
    if done.returncode or done.stderr:
        return done.stderr.strip() or f"sqlite3 exited {done.returncode}"
    check = sqlite(tmp, "PRAGMA integrity_check;")
    if check.returncode or check.stdout.strip() != "ok":
        return f"integrity_check: {(check.stdout + check.stderr).strip()[:300]}"
    os.chown(tmp, info.st_uid, info.st_gid)   # so a restore can copy it back as it is
    os.chmod(tmp, stat.S_IMODE(info.st_mode))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    os.replace(tmp, target)
    return None


def main():
    os.umask(0o077)
    out, volumes_dir, *named = sys.argv[1:]
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, ".copy.tmp")
    if "'" in tmp:
        sys.exit(f"the output folder cannot have a quote in its name: {out}")
    roots = [(volumes_dir, "", SKIP)]
    roots += [(path, name, set()) for name, path in (item.split("=", 1) for item in named)]
    errors, copied = [], 0
    for root, name, skip in roots:
        if not os.path.isdir(root):
            errors.append(f"{root} is not a folder")
            continue
        for source in databases(root, skip, errors):
            target = os.path.join(out, name, os.path.relpath(source, root))
            for _ in range(3):
                try:
                    problem = copy(source, target, tmp)
                except (OSError, subprocess.TimeoutExpired) as error:
                    problem = str(error)
                # a lock was already waited for: trying again only makes the run long
                if problem is None or LOCKED in problem or not os.path.exists(source):
                    break
            if problem is None:
                copied += 1
                print(f"copied {os.path.relpath(target, out)}")
            elif LOCKED in problem and os.path.relpath(source, volumes_dir) in KNOWN_LOCKED and not name:
                print(f"known locked, left to Backrest: {source}")
            elif os.path.exists(source):
                errors.append(f"{source}: {problem}")
    scrub(tmp)
    for error in errors:
        print(f"FAILED: {error}", file=sys.stderr)
    print(f"{copied} databases copied, {len(errors)} failed")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
