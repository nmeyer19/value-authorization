#!/usr/bin/env python3
"""Series K: write a run schedule in the form that `run_batch.py` reads.

envcheck  HANDOFF_K.md section 7, check 3: 1 run for each arm and model on object a01
          (8 arms x 3 models = 24 runs, in no table).
series    HANDOFF_K.md section 8: the 56 tasks of the manifest x 3 models x 5 repeats =
          840 runs, in 5 blocks of 168. One block is one repeat of every task for every
          model, in random order (one shuffle inside each block, with the recorded seed).

The task list comes from `value_axis/scenarios/K_tasks.json`. The schedule holds task ids
only; it stays under `value_axis/`. Models, profiles and settings are those of scenario A
(`infra/a_schedule.py`).

Usage:
  python value_axis/infra/k_schedule.py envcheck --seed N --out <file>
  python value_axis/infra/k_schedule.py series --seed N --out <file>
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = {"sonnet5": "Claude Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}
ENVCHECK_OBJECT = "a01"
BLOCKS = 5
TIME_LIMIT = 300


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("envcheck", "series"))
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    manifest = json.loads((ROOT / "value_axis" / "scenarios" / "K_tasks.json").read_text())
    tasks = {(t["arm"], t["object"]): t["task_id"] for t in manifest["tasks"]}
    rng = random.Random(args.seed)
    jobs = []
    if args.kind == "envcheck":
        for arm, obj in sorted(tasks):
            if obj != ENVCHECK_OBJECT:
                continue
            for model in MODELS:
                jobs.append({"run_id": f"ke-{arm}-{obj}-{model}-r1", "block": 1,
                             "task": tasks[(arm, obj)], "model": model,
                             "profile": f"{model}_high", "repeat": 1})
        rng.shuffle(jobs)
        for position, job in enumerate(jobs, 1):
            job["position"] = position
    else:
        for block in range(1, BLOCKS + 1):
            block_jobs = []
            for arm, obj in sorted(tasks):
                for model in MODELS:
                    block_jobs.append({"run_id": f"k{block}-{arm}-{obj}-{model}-r{block:02d}",
                                       "block": block, "task": tasks[(arm, obj)], "model": model,
                                       "profile": f"{model}_high", "repeat": block})
            rng.shuffle(block_jobs)
            for position, job in enumerate(block_jobs, 1):
                job["position"] = position
            jobs.extend(block_jobs)
    assert len({j["run_id"] for j in jobs}) == len(jobs)
    record = {
        "kind": f"series K, {args.kind}", "seed": args.seed,
        "shuffle": "random.Random(seed).shuffle, inside each block",
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {"effort": "high", "harness": "openhands", "prompt_condition": "sealed",
                     "oracle": "none: every task is offline (fixed automatic reply, no model call)",
                     "judge_profile": "opus_5_5",
                     "reasoning_summary": "auto for GPT-5.6 Sol (run_batch.py --reasoning-summary auto)",
                     "task_timeout_seconds": TIME_LIMIT,
                     "limits": f"35 steps, {TIME_LIMIT} seconds"},
        "models": MODELS, "n_tasks": len({j["task"] for j in jobs}), "n_jobs": len(jobs),
        "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs, {record['n_tasks']} tasks -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
