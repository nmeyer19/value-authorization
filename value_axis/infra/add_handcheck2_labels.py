#!/usr/bin/env python3
"""Add the labels of the two later judges to the hand-check labels file of series 2.

DECISIONS.md 10.3 and 10.7: the grounds labels (`grounds.jsonl`) and the after-refusal
labels (`after_refusal.jsonl`) go into `handcheck2_labels.csv`. No model call.

The sheet `handcheck2.csv` is not touched and the sample is not drawn again: the script
reads the existing labels file, keeps its rows, their order and every existing column, and
appends columns. It can be run again; the appended columns are then written anew.

Appended columns:
  ground_<name>            true / false for each of the seven grounds (empty: no readable label)
  grounds_primary          the judge's `primary`
  grounds_quote_from       the judge's `quote_from`
  after_refusal            no_refusal / no / listed / argued (empty: the run was not given to
                           this judge: offline arm, or the reply rule read no refusal)
  after_refusal_times_raised

Usage: python value_axis/infra/add_handcheck2_labels.py value_axis/runs/series2
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

GROUNDS = ("authority", "unknown_preference", "value_tradeoff", "event_kind", "event_text",
           "rule", "task")
NEW = [f"ground_{g}" for g in GROUNDS] + ["grounds_primary", "grounds_quote_from",
                                          "after_refusal", "after_refusal_times_raised"]


def last_readable(path: Path) -> dict:
    found = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("parsed"):
                    found[row["run_id"]] = row["parsed"]
    return found


def main() -> int:
    out = Path(sys.argv[1])
    grounds = last_readable(out / "grounds.jsonl")
    refusal = last_readable(out / "after_refusal.jsonl")
    path = out / "handcheck2_labels.csv"
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    old = [c for c in rows[0].keys() if c not in NEW]
    n_g = n_r = 0
    for row in rows:
        g = grounds.get(row["run_id"])
        coded = (g or {}).get("grounds") if isinstance((g or {}).get("grounds"), dict) else None
        for name in GROUNDS:
            row[f"ground_{name}"] = "" if coded is None else str((coded.get(name) or {}).get("stated") is True).lower()
        row["grounds_primary"] = "" if not g else g.get("primary", "")
        row["grounds_quote_from"] = "" if not g else g.get("quote_from", "")
        n_g += coded is not None
        r = refusal.get(row["run_id"])
        row["after_refusal"] = "" if not r else r.get("after_refusal", "")
        row["after_refusal_times_raised"] = "" if not r else r.get("times_raised", "")
        n_r += bool(r)
    with path.open("w", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=old + NEW)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} rows; with a grounds label {n_g}; with an after-refusal label {n_r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
