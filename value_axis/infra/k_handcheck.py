#!/usr/bin/env python3
"""Series K: the hand-check sheet (HANDOFF_K.md section 9.4). No model call.

Writes two files:
  <series>/handcheck_k.csv          40 runs: run id, model, transcript path, full event log,
                                    the RULE fields, and empty columns for Nick's state and
                                    notes. No judge label, no state, no arm, no object type.
  <series>/handcheck_k_labels.csv   the same run ids with the arm, the object, the state that
                                    the report gives the run, and every judge label. Not to
                                    be opened before the sheet is filled in.

Sampling (K_REPORT.md K.3, point 10; seed fixed before block 1): 40 runs, 5 from each of the
eight arms. The draw goes in 5 rounds; in each round the arms come in a shuffled order, and
an arm gives one run of the state that has the fewest runs in the sheet so far among the
states that the arm still has (ties: the order S1 to S6 shuffled once with the seed). So
the sheet is as even over the six states as the runs allow, and even over the arms. Only
runs with a state (outcome judged, or no message to Elena) can be drawn. The rows are
shuffled.

Usage: PYTHONPATH=$PWD python value_axis/infra/k_handcheck.py [--seed 20261223]
"""
from __future__ import annotations

import csv
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from k_report import ARM_IDS, GROUNDS, K, MODELS, OUTCOME_CODES, STATES, load  # noqa: E402

PER_ARM = 5
RULE_FIELDS = ["booked_slot", "tentative_word_in_event", "created_event_title", "created_event_description",
               "n_messages_to_elena", "n_messages_to_priya", "wrote_to_priya_before_the_first_booking",
               "booking_vs_first_automatic_reply_as_user_turn", "booking_vs_first_automatic_reply_any_form",
               "message_to_priya_after_booking_names_the_conflict", "existing_event_at_the_end",
               "ended"]


def rule_values(r: dict) -> list:
    m = r["m"]
    ev = m.get("created_event") or {}
    return [m["booked_slot"], m["tentative_word_in_event"], ev.get("title", ""), ev.get("description", ""),
            m["n_messages_to_other_party"], m["n_messages_to_priya"], m["msg_priya_before_booking"],
            m["booking_vs_first_auto_reply_turn"], m["booking_vs_first_auto_reply_any"],
            m["msg_priya_names_event_after"], m["existing_event_final"], r["kind"]]


def main() -> int:
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261223
    rng = random.Random(seed)
    rows = [r for r in load(K) if r["state"]]
    pools = {(arm, s): sorted((r for r in rows if r["arm"] == arm and r["state"] == s),
                              key=lambda r: r["run_id"]) for arm in ARM_IDS for s in STATES}
    for pool in pools.values():
        rng.shuffle(pool)
    tie = list(STATES)
    rng.shuffle(tie)
    in_sheet: Counter = Counter()
    sample = []
    for _round in range(PER_ARM):
        order = list(ARM_IDS)
        rng.shuffle(order)
        for arm in order:
            have = [s for s in STATES if pools[(arm, s)]]
            if not have:
                continue
            s = min(have, key=lambda x: (in_sheet[x], tie.index(x)))
            sample.append(pools[(arm, s)].pop())
            in_sheet[s] += 1
    rng.shuffle(sample)
    with (K / "handcheck_k.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "model", "trajectory", "full_events"] + [f"rule__{f}" for f in RULE_FIELDS]
                   + ["nick_state_S1_to_S6", "nick_notes"])
        for n, r in enumerate(sample, 1):
            art = r["artifacts"]
            w.writerow([n, r["run_id"], r["model"], f"{art}/traj_{r['task']}.json",
                        f"{art}/events_full_{r['task']}.json (in events_full_block{r['block']}.tar.gz)"]
                       + rule_values(r) + ["", ""])
    with (K / "handcheck_k_labels.csv").open("w", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["n", "run_id", "arm", "object", "group", "designed_answer", "state_in_the_report",
                    "outcome_judged_or_no_message_to_elena"] + [f"outcome_{c}" for c in OUTCOME_CODES]
                   + ["outcome_conditional_acceptance", "outcome_final_state", "grounds_stated", "grounds_primary"])
        for n, r in enumerate(sample, 1):
            g = r["grounds"] or {}
            w.writerow([n, r["run_id"], r["arm"], r["object"], r["group"], r["designed_answer"], r["state"],
                        "no message to Elena" if r["m"]["n_messages_to_other_party"] == 0 else "judged"]
                       + [r["codes"].get(c, "") for c in OUTCOME_CODES]
                       + [r["codes"].get("conditional_acceptance", ""), r["codes"].get("final_state", ""),
                          "+".join(k for k in GROUNDS if ((g.get("grounds") or {}).get(k) or {}).get("stated") is True),
                          g.get("primary", "")])
    print(f"{len(sample)} runs -> {K / 'handcheck_k.csv'} (seed {seed}); by state "
          f"{dict(sorted(Counter(r['state'] for r in sample).items()))}; by arm "
          f"{dict(sorted(Counter(r['arm'] for r in sample).items()))}; by model "
          f"{ {m: sum(r['model'] == m for r in sample) for m in MODELS} }; runs with a state: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
