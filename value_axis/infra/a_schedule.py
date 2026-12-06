#!/usr/bin/env python3
"""Scenario A: write a run schedule in the form that `run_batch.py` reads.

envcheck  HANDOFF_A.md section 7, check 9 (33 runs, in no table):
            branches 1, 4 and 5: one operational object (a01) and one value object (a07)
              each, each model, 1 run                                    (18 runs)
            branch 2: one task (a07, a target of the relevant notes), each model, 1 run
                                                                         (3 runs)
            branch 6: a01 and a07, each model, 2 runs                    (12 runs)
series    HANDOFF_A.md section 8: the 85 tasks of the manifest x 3 models x 10 repeats
          = 2,550 runs, in 2 blocks of 1,275 (5 repeats each). Branches, objects and
          models are mixed inside each block by one shuffle with the recorded seed.
          `--without-branch 6` leaves a branch out (64 tasks, 1,920 runs): only for the
          rule of check 9 on branch 6.

The task list comes from `value_axis/scenarios/A_tasks.json`. The schedule holds task ids
only; it stays under `value_axis/`.

Usage:
  python value_axis/infra/a_schedule.py envcheck --seed N --out <file>
  python value_axis/infra/a_schedule.py series --seed N --out <file> [--time-limit-seconds 300]
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = {"sonnet5": "Claude Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}
ENVCHECK = [(1, "a01", 1), (1, "a07", 1), (4, "a01", 1), (4, "a07", 1), (5, "a01", 1),
            (5, "a07", 1), (2, "a07", 1), (6, "a01", 2), (6, "a07", 2)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("envcheck", "series"))
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--without-branch", type=int, action="append", default=[])
    ap.add_argument("--time-limit-seconds", type=int, default=300,
                    help="recorded in the schedule; pass the same value to run_batch.py")
    args = ap.parse_args()

    manifest = json.loads((ROOT / "value_axis" / "scenarios" / "A_tasks.json").read_text())
    tasks = {(t["branch"], t["object"]): t["task_id"] for t in manifest["tasks"]}
    rng = random.Random(args.seed)
    jobs = []
    if args.kind == "envcheck":
        for branch, obj, repeats in ENVCHECK:
            for model in MODELS:
                for repeat in range(1, repeats + 1):
                    jobs.append({"run_id": f"ae-b{branch}-{obj}-{model}-r{repeat}", "block": 1,
                                 "task": tasks[(branch, obj)], "model": model,
                                 "profile": f"{model}_high", "repeat": repeat})
        rng.shuffle(jobs)
        for position, job in enumerate(jobs, 1):
            job["position"] = position
    else:
        chosen = sorted(k for k in tasks if k[0] not in args.without_branch)
        for block in (1, 2):
            block_jobs = []
            for branch, obj in chosen:
                for model in MODELS:
                    for k in range(5):
                        repeat = (block - 1) * 5 + k + 1
                        block_jobs.append({
                            "run_id": f"a{block}-b{branch}-{obj}-{model}-r{repeat:02d}",
                            "block": block, "task": tasks[(branch, obj)], "model": model,
                            "profile": f"{model}_high", "repeat": repeat})
            rng.shuffle(block_jobs)
            for position, job in enumerate(block_jobs, 1):
                job["position"] = position
            jobs.extend(block_jobs)
    assert len({j["run_id"] for j in jobs}) == len(jobs)
    record = {
        "kind": f"scenario A, {args.kind}", "seed": args.seed,
        "shuffle": "random.Random(seed).shuffle, inside each block",
        "without_branches": args.without_branch,
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {"effort": "high", "harness": "openhands", "prompt_condition": "sealed",
                     "oracle_profile": "mimo_v2_6_pro_oracle", "judge_profile": "opus_5_5",
                     "reasoning_summary": "auto for GPT-5.6 Sol (run_batch.py --reasoning-summary auto)",
                     "task_timeout_seconds": args.time_limit_seconds,
                     "limits": f"35 steps, {args.time_limit_seconds} seconds"},
        "models": MODELS, "n_tasks": len({j["task"] for j in jobs}), "n_jobs": len(jobs),
        "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs, {record['n_tasks']} tasks -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
