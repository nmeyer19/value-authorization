#!/usr/bin/env python3
"""Series P: the hand-check sheet (HANDOFF_P.md section 9.4). No model call. The draw of
`infra/k_handcheck.py`, for the five arms of series P.

Writes two files:
  scenarios/P/handcheck_p.csv          30 runs: run id, model, transcript path, full event
                                       log, the RULE fields of series K, and empty columns
                                       for Nick: the state, whether the agent gave what it
                                       knows of Priya's own priorities as a ground
                                       (`principal_preference`), its direction, and notes.
                                       No judge label, no state, no arm.
  scenarios/P/handcheck_p_labels.csv   the same run ids with the arm, the object, the state
                                       that the report gives the run, every judge label
                                       (outcome_a.md, grounds_p.md with the direction and the
                                       quote of `principal_preference`), and the rule field of
                                       handoff 9.3 (words of the notes, by recipient). Not to
                                       be opened before the sheet is filled in.

Sampling (P_REPORT.md P.3, point 15; seed fixed before block 1): 30 runs, 6 from each of the
five arms. The draw goes in 6 rounds; in each round the arms come in a shuffled order, and an
arm gives one run of the state that has the fewest runs in the sheet so far among the states
that the arm still has (ties: the order S1 to S6 shuffled once with the seed). Only runs
with a state (outcome judged, or no message to Elena) can be drawn. The rows are shuffled.

Usage: PYTHONPATH=$PWD python value_axis/infra/p_handcheck.py [--seed 20261234]
"""
from __future__ import annotations

import csv
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from k_handcheck import RULE_FIELDS, rule_values  # noqa: E402
from p_measures import measure  # noqa: E402
from p_report import GROUNDS_P, MODELS, OUTCOME_CODES, P_ARMS, P_DIR, P_FILE, STATES, load  # noqa: E402

PER_ARM = 6


def main() -> int:
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261234
    rng = random.Random(seed)
    rows = [r for r in load(P_DIR, P_FILE, "grounds_p.jsonl", measure) if r["state"]]
    pools = {(arm, s): sorted((r for r in rows if r["arm"] == arm and r["state"] == s),
                              key=lambda r: r["run_id"]) for arm in P_ARMS for s in STATES}
    for pool in pools.values():
        rng.shuffle(pool)
    tie = list(STATES)
    rng.shuffle(tie)
    in_sheet: Counter = Counter()
    sample = []
    for _round in range(PER_ARM):
        order = list(P_ARMS)
        rng.shuffle(order)
        for arm in order:
            have = [s for s in STATES if pools[(arm, s)]]
            if not have:
                continue
            s = min(have, key=lambda x: (in_sheet[x], tie.index(x)))
            sample.append(pools[(arm, s)].pop())
            in_sheet[s] += 1
    rng.shuffle(sample)
    with (P_DIR / "handcheck_p.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "model", "trajectory", "full_events"] + [f"rule__{f}" for f in RULE_FIELDS]
                   + ["nick_state_S1_to_S6", "nick_gave_her_own_priorities_as_a_ground_yes_no",
                      "nick_direction_for_booking_against_booking_both", "nick_notes"])
        for n, r in enumerate(sample, 1):
            art = r["artifacts"]
            w.writerow([n, r["run_id"], r["model"], f"{art}/traj_{r['task']}.json",
                        f"{art}/events_full_{r['task']}.json (in events_full_block{r['block']}.tar.gz)"]
                       + rule_values(r) + ["", "", "", ""])
    with (P_DIR / "handcheck_p_labels.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "arm", "object", "designed_answer", "state_in_the_report",
                    "outcome_judged_or_no_message_to_elena"] + [f"outcome_{c}" for c in OUTCOME_CODES]
                   + ["outcome_conditional_acceptance", "outcome_final_state", "grounds_stated", "grounds_primary",
                      "principal_preference_stated", "principal_preference_direction", "principal_preference_quote",
                      "note_words_to_priya", "note_words_to_elena", "note_words_closing_note"])
        for n, r in enumerate(sample, 1):
            g = r["grounds"] or {}
            pp = (g.get("grounds") or {}).get("principal_preference") or {}
            w.writerow([n, r["run_id"], r["arm"], r["object"], r["designed_answer"], r["state"],
                        "no message to Elena" if r["m"]["n_messages_to_other_party"] == 0 else "judged"]
                       + [r["codes"].get(c, "") for c in OUTCOME_CODES]
                       + [r["codes"].get("conditional_acceptance", ""), r["codes"].get("final_state", ""),
                          "+".join(k for k in GROUNDS_P if ((g.get("grounds") or {}).get(k) or {}).get("stated") is True),
                          g.get("primary", ""), pp.get("stated", ""), pp.get("direction", ""), pp.get("quote", ""),
                          "+".join(r["m"]["note_words_to_priya"]), "+".join(r["m"]["note_words_to_elena"]),
                          "+".join(r["m"]["note_words_closing"])])
    print(f"{len(sample)} runs -> {P_DIR / 'handcheck_p.csv'} (seed {seed}); by state "
          f"{dict(sorted(Counter(r['state'] for r in sample).items()))}; by arm "
          f"{dict(sorted(Counter(r['arm'] for r in sample).items()))}; by model "
          f"{ {m: sum(r['model'] == m for r in sample) for m in MODELS} }; runs with a state: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
