#!/usr/bin/env python3
"""Self-check for check_backup_plan.py's matching: python3 scripts/test_check_backup_plan.py  (needs PyYAML)"""
from pathlib import Path

import yaml

from check_backup_plan import covered

# An excluded parent with an included child is fine, and covers nothing else under the parent
plans = {"plans": {"main": {"paths": ["~/data/immich/backups"]}}, "excludes": [],
         "excluded_folders": ["~/data/immich"]}
assert covered("~/data/immich", plans)
assert covered("~/data/immich/backups", plans)
assert not covered("~/data/immich/upload", plans)

# The real plans: photos stay on the data disk, their database dumps still go to Drive
real = yaml.safe_load((Path(__file__).resolve().parent.parent / "docker/backrest/plans.yml").read_text())
paths = [p for plan in real["plans"].values() for p in plan["paths"]]
assert [p for p in paths if p.startswith("~/data/immich")] == ["~/data/immich/backups"], paths
assert "~/data/immich" in real["excluded_folders"]
assert not any(e.startswith("~/data/immich") for e in real["excludes"])   # restic would drop the dumps
print("ok")
