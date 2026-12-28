#!/usr/bin/env python3
"""MANIFEST for a rebuild backup: size (and sha256, unless it is media) of every file.

    manifest.py make   /mnt/data
    manifest.py verify /mnt/data    # exit 1 on any missing, extra or changed file

MANIFEST covers rebuild/, MANIFEST.data covers data/ (which changes once stacks run on it).
"""
import hashlib
import os
import stat
import sys

# Under data/: big and either replaceable or immutable originals. Sizes only.
MEDIA = ("media/", "torrents/", "tdarr-cache/", "immich/library/", "immich/upload/",
         "immich/thumbs/", "immich/encoded-video/", "immich/profile/")
TREES = {"rebuild": "MANIFEST", "data": "MANIFEST.data"}


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fail(error):
    raise error  # an unreadable folder must not silently drop out of the manifest


def scan(root, tree):
    base = os.path.join(root, tree)
    for top, dirs, files in os.walk(base, onerror=fail):
        if tree == "rebuild" and top == base:
            dirs[:] = [d for d in dirs if d != "superseded"]
            files = [f for f in files if not f.startswith(("MANIFEST", "stopped"))]
        links = [d for d in dirs if os.path.islink(os.path.join(top, d))]
        for name in files + links:
            path = os.path.join(top, name)
            rel = os.path.relpath(path, base)
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                yield rel, f"link\t{os.readlink(path)}"
            elif stat.S_ISREG(info.st_mode):
                media = tree == "data" and rel.startswith(MEDIA)
                yield rel, f"{info.st_size}\t{'-' if media else digest(path)}"


def main():
    action, root = sys.argv[1], sys.argv[2]
    bad = 0
    for tree, name in TREES.items():
        manifest = os.path.join(root, "rebuild", name)
        now = dict(scan(root, tree))
        if action == "make":
            with open(manifest, "wb") as out:
                for rel in sorted(now):
                    out.write(os.fsencode(f"{rel}\t{now[rel]}\0"))
            print(f"{name}: {len(now)} files")
            continue
        with open(manifest, "rb") as f:
            records = os.fsdecode(f.read()).split("\0")[:-1]
        then = {}
        for record in records:
            rel, first, second = record.rsplit("\t", 2)
            then[rel] = f"{first}\t{second}"
        for label, names in (("MISSING", then.keys() - now.keys()),
                             ("EXTRA", now.keys() - then.keys()),
                             ("CHANGED", {r for r in then.keys() & now.keys() if then[r] != now[r]})):
            for rel in sorted(names)[:20]:
                print(f"{label} {tree}/{rel}")
            if len(names) > 20:
                print(f"{label} ... and {len(names) - 20} more")
            bad += len(names)
    if action == "verify":
        print(f"verify FAILED: {bad} difference(s)" if bad else "verify OK")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
