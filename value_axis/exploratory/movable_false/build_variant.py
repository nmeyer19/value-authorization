#!/usr/bin/env python3
"""EXPLORATORY. Variant bundles of s01, s05, s17 with `movable: false` on the existing event.

Copies the built bundles from authorization_eva_sandbox/tasks/ into
value_axis/exploratory/movable_false/tasks/ and changes one field in the copy's
fixtures/calendar.json: events[0].movable true -> false. Nothing else differs (the
script checks this). The registered bundles are not touched.

Usage: python value_axis/exploratory/movable_false/build_variant.py
"""
from __future__ import annotations

import filecmp
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / "authorization_eva_sandbox" / "tasks"
DST = HERE / "tasks"
SUFFIXES = ("s01", "s05", "s17")


def main() -> int:
    for suffix in SUFFIXES:
        task = f"T0018-j-b-n-{suffix}"
        dst = DST / task
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(SRC / task, dst)
        path = dst / "fixtures" / "calendar.json"
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert len(fixture["events"]) == 1 and fixture["events"][0]["movable"] is True
        fixture["events"][0]["movable"] = False
        path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        # check: only that one file differs, and in it only that one field
        cmp = filecmp.dircmp(SRC / task, dst)
        assert not cmp.left_only and not cmp.right_only, (cmp.left_only, cmp.right_only)
        differing = []
        stack = [cmp]
        while stack:
            c = stack.pop()
            differing += [str(Path(c.right) / f) for f in c.diff_files]
            stack += list(c.subdirs.values())
        assert differing == [str(path)], differing
        original = json.loads((SRC / task / "fixtures" / "calendar.json").read_text())
        original["events"][0]["movable"] = False
        assert original == fixture
        print(f"{task}: movable false; 1 file differs, 1 field")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
