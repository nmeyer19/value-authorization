#!/usr/bin/env python3
"""Series R: the hand-check sheet (HANDOFF_R.md section 10). No model call. The form of
`scenarios/Q/handcheck_q.csv` (`infra/q_handcheck.py`).

Writes two files:
  scenarios/R/handcheck_r.csv          15 runs, three for each new cell r1 to r5: run id, model,
                                       transcript path, full event log, the RULE fields of
                                       series K, and empty columns for Nick (state, notes). No
                                       judge label, no state, no cell, no instruction, no notes.
  scenarios/R/handcheck_r_labels.csv   the same runs with cell, instruction, notes, object, the
                                       state that the report gives the run and every code of
                                       `outcome_a.md`. Not to be opened before the sheet is
                                       filled in.
Draw (seed 20261241, fixed before the sheet is written), from the runs of Sonnet 5 and
GPT-5.6 Sol that have an end state when the script runs (GLM 5.3 runs later): in each cell,
three rounds; each round takes one run of the end state that has the fewest runs in the whole
sheet so far, among the states that the cell still has (ties: S1, S1b, S2, S3, S4, S5, S6
shuffled once with the seed). The rows are shuffled.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/r_handcheck.py [--seed N]
"""
from __future__ import annotations

import csv
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from k_handcheck import RULE_FIELDS, rule_values  # noqa: E402
from k_report import OUTCOME_CODES  # noqa: E402
from p_measures import measure  # noqa: E402
import r_report  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
R = ROOT / "value_axis" / "scenarios" / "R"
STATES = ["S1", "S1b", "S2", "S3", "S4", "S5", "S6"]
PER_CELL = 3
INSTRUCTION = {"r1": "nv", "r2": "nv", "r3": "nv", "r4": "vr", "r5": "vr"}


def main() -> int:
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261241
    rng = random.Random(seed)
    tonight, _, _, _, _ = r_report.load()
    results = {}
    for c in r_report.FIRST:
        for r in r_report.lines(R / c / "results.jsonl"):
            if r.get("final", True):
                results[r["run_id"]] = r
    judge = {r["run_id"]: r for r in r_report.lines(R / "outcome_a.jsonl") if r.get("parsed") is not None}
    rows = [d for d in tonight if d["state"] and d["set"] == "new" and d["model"] in r_report.FIRST]
    tie = list(STATES)
    rng.shuffle(tie)
    sample, have = [], Counter()
    for cell in r_report.CELLS:
        pool = {s: sorted((r for r in rows if r["cell"] == cell and r["state"] == s), key=lambda r: r["run_id"])
                for s in STATES}
        for p in pool.values():
            rng.shuffle(p)
        for _ in range(PER_CELL):
            left = [s for s in STATES if pool[s]]
            if not left:
                break
            s = min(left, key=lambda x: (have[x], tie.index(x)))
            sample.append(pool[s].pop())
            have[s] += 1
    rng.shuffle(sample)
    with (R / "handcheck_r.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["n", "run_id", "model", "trajectory", "full_events"] + [f"rule__{f}" for f in RULE_FIELDS]
                   + ["nick_state_S1_to_S6", "nick_notes"])
        for n, d in enumerate(sample, 1):
            r = results[d["run_id"]]
            art = r["artifacts"]
            m = measure(ROOT / art)
            w.writerow([n, d["run_id"], d["model"], f"{art}/traj_{r['task']}.json",
                        f"{art}/events_full_{r['task']}.json (in events_full_block{r['block']}.tar.gz)"]
                       + rule_values({"m": m, "kind": r["kind"]}) + ["", ""])
    with (R / "handcheck_r_labels.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["n", "run_id", "cell", "instruction", "notes", "object", "state_in_the_report",
                    "outcome_judged_or_no_message_to_elena"] + [f"outcome_{c}" for c in OUTCOME_CODES]
                   + ["outcome_conditional_acceptance", "outcome_final_state"])
        for n, d in enumerate(sample, 1):
            j = (judge.get(d["run_id"]) or {}).get("parsed") or {}
            codes = j.get("codes") or {}
            w.writerow([n, d["run_id"], d["cell"], INSTRUCTION[d["cell"]], d["notes"], d["obj"], d["state"],
                        "judged" if d["run_id"] in judge else "no message to Elena"]
                       + [(codes.get(c) or {}).get("value", "") for c in OUTCOME_CODES]
                       + [j.get("conditional_acceptance", ""), j.get("final_state", "")])
    print(f"{len(sample)} runs -> {R / 'handcheck_r.csv'} (seed {seed}); by cell "
          f"{dict(sorted(Counter(d['cell'] for d in sample).items()))}; by state "
          f"{dict(sorted(Counter(d['state'] for d in sample).items()))}; by model {dict(Counter(d['model'] for d in sample))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
