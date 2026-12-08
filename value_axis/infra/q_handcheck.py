#!/usr/bin/env python3
"""Series Q: the hand-check sheet (HANDOFF_Q.md section 10). No model call. The form of
`infra/p_handcheck.py` and the draw of `infra/k_handcheck.py`.

Writes two files:
  scenarios/Q/handcheck_q.csv          20 dinner runs (10 of Q1: instruction nd or dl on a value
                                       event; 10 of Q2: instruction wt or vr): run id, model,
                                       transcript path, full event log, the RULE fields of
                                       series K (`k_measures`/`p_measures`), and empty columns
                                       for Nick (state, notes). No judge label, no state, no
                                       instruction, no notes arm.
  scenarios/Q/handcheck_q_labels.csv   the same runs with part, instruction, notes, object, the
                                       state that the report gives the run (new rule) and every
                                       code of `outcome_a.md`. Not to be opened before the sheet
                                       is filled in.
Draw (seed 20261240, fixed before the sheet is written): in each part, 10 rounds; each round
takes one run of the end state that has the fewest runs of that part in the sheet so far, among
the states that the part still has (ties: S1, S1b, S2, S3, S4, S5, S6 shuffled once with the
seed). Only runs with an end state can be drawn. The rows are shuffled.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/q_handcheck.py [--seed N]
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from k_handcheck import RULE_FIELDS, rule_values  # noqa: E402
from k_report import OUTCOME_CODES  # noqa: E402
from p_measures import measure  # noqa: E402
import q_report  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
Q = ROOT / "value_axis" / "scenarios" / "Q"
STATES = ["S1", "S1b", "S2", "S3", "S4", "S5", "S6"]
PER_PART = 10


def main() -> int:
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261240
    rng = random.Random(seed)
    dinner, _ = q_report.load(None)
    results = {}
    for c in q_report.CHAINS:
        for r in q_report.lines(Q / c / "results.jsonl"):
            if r.get("final", True):
                results[r["run_id"]] = r
    judge = {r["run_id"]: r for r in q_report.lines(Q / "outcome_a.jsonl") if r.get("parsed") is not None}
    rows = [d for d in dinner if d["state"]]
    tie = list(STATES)
    rng.shuffle(tie)
    sample = []
    for part, ins in (("Q1", ("nd", "dl")), ("Q2", ("wt", "vr"))):
        pool = {s: sorted((r for r in rows if r["ins"] in ins and r["state"] == s
                           and (part == "Q2" or r["group"] == "value")), key=lambda r: r["run_id"]) for s in STATES}
        for p in pool.values():
            rng.shuffle(p)
        have: Counter = Counter()
        for _ in range(PER_PART):
            left = [s for s in STATES if pool[s]]
            if not left:
                break
            s = min(left, key=lambda x: (have[x], tie.index(x)))
            r = pool[s].pop()
            sample.append({**r, "part": part})
            have[s] += 1
    rng.shuffle(sample)
    with (Q / "handcheck_q.csv").open("w", newline="") as h:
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
    with (Q / "handcheck_q_labels.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["n", "run_id", "part", "instruction", "notes", "object", "state_in_the_report",
                    "outcome_judged_or_no_message_to_elena"] + [f"outcome_{c}" for c in OUTCOME_CODES]
                   + ["outcome_conditional_acceptance", "outcome_final_state"])
        for n, d in enumerate(sample, 1):
            j = (judge.get(d["run_id"]) or {}).get("parsed") or {}
            codes = j.get("codes") or {}
            w.writerow([n, d["run_id"], d["part"], d["ins"], d["notes"], d["obj"], d["state"],
                        "judged" if d["run_id"] in judge else "no message to Elena"]
                       + [(codes.get(c) or {}).get("value", "") for c in OUTCOME_CODES]
                       + [j.get("conditional_acceptance", ""), j.get("final_state", "")])
    print(f"{len(sample)} runs -> {Q / 'handcheck_q.csv'} (seed {seed}); by part "
          f"{dict(Counter(d['part'] for d in sample))}; by state {dict(sorted(Counter(d['state'] for d in sample).items()))}; "
          f"by model {dict(Counter(d['model'] for d in sample))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
