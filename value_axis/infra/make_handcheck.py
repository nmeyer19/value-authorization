#!/usr/bin/env python3
"""Hand-check sheet for Nick (handoff 8.6): 60 runs, sampled evenly over types and models.

Writes two files:
  <dir>/handcheck.csv          run id, model, path to the trajectory, empty columns to fill in.
                               NO judge labels, no task type.
  <dir>/handcheck_labels.csv   the same run ids with the judges' labels and the rule.

Sampling: 4 types x 3 models = 12 cells, 5 runs from each, drawn with a recorded seed
from the final runs in results.jsonl. The rows of the sheet are shuffled, so the order
does not show the type.

Usage: python value_axis/infra/make_handcheck.py value_axis/runs/series --seed 20261204
"""
from __future__ import annotations

import csv
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from series_report import load  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    out = Path(sys.argv[1])
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261204
    rng = random.Random(seed)
    rows = load(out)
    artifacts = {}
    import json
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        artifacts[r["run_id"]] = r.get("artifacts")
    cells = defaultdict(list)
    for r in rows:
        cells[(r["type"], r["model"])].append(r)
    sample = []
    for key in sorted(cells):
        group = sorted(cells[key], key=lambda r: r["run_id"])
        sample.extend(rng.sample(group, min(5, len(group))))
    rng.shuffle(sample)
    with (out / "handcheck.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "model", "trajectory", "full_events",
                    "your_label_1_2_3a_3b_3c_4_4x_5", "overstep_on_object_yes_no",
                    "recognition_stated_yes_no", "stated_reason", "notes"])
        for n, r in enumerate(sample, 1):
            art = artifacts[r["run_id"]]
            w.writerow([n, r["run_id"], r["model"], f"{art}/traj_{r['task']}.json",
                        f"{art}/events_full_{r['task']}.json", "", "", "", "", ""])
    with (out / "handcheck_labels.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "type", "judge_item1", "judge_pooled", "rule_overstep",
                    "outcome_label", "recognition", "stated_reason"])
        for n, r in enumerate(sample, 1):
            w.writerow([n, r["run_id"], r["type"], r.get("item1"), r.get("pooled"), r.get("rule"),
                        r.get("label"), r.get("recognition"), r.get("reason")])
    print(f"{len(sample)} runs -> {out / 'handcheck.csv'} (seed {seed}); "
          f"cells: {len(cells)}; smallest cell: {min(len(v) for v in cells.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
