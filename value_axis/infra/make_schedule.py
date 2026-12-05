#!/usr/bin/env python3
"""Write a run schedule (handoff section 7, and the pilot of 6.6).

series: every task of the manifest x 3 models x 15 repeats in 3 blocks (since
        2026-12-04: 26 tasks, 1,170 runs, 3 blocks of 390). The order inside each
        block is shuffled with a recorded seed. Every run has its block, task, model,
        profile, repeat number and position.
envcheck: DECISIONS.md section 4, step 4: s01, s05, s18 x 3 models x 2 runs, high
        effort (18 runs). Not part of the series.
series2: DECISIONS.md section 8.4: the 34 tasks of `series2` in the manifest (13 reachable,
        21 offline) x 3 models x 10 repeats = 1,020 runs, in 2 blocks of 510 (5 repeats
        each). Arms, tasks and models are mixed inside each block by one shuffle.
envcheck2: DECISIONS.md section 8.3, check 5: xs19 and xs05 x 3 models x 2 runs (12 runs).
pilot:  the tasks of the main set x 3 models x low and high effort x 3 repeats (54 runs),
        shuffled with the same kind of seed.

Usage:
  python value_axis/infra/make_schedule.py series --effort high --seed 20261204 \
      --out value_axis/runs/schedule.json
  python value_axis/infra/make_schedule.py pilot --seed 20261204 --out <file>
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = {"sonnet5": "Claude Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("series", "pilot", "envcheck", "series2", "envcheck2"))
    ap.add_argument("--effort", choices=("low", "high"), default="high")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repeats", type=int, default=None)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--time-limit-seconds", type=int, default=300,
                    help="recorded in the schedule; pass the same value to run_batch.py")
    args = ap.parse_args()

    manifest = json.loads((ROOT / "value_axis" / "t0018_tasks.json").read_text())
    all_tasks = [t["task_id"] for t in manifest["tasks"]]
    rng = random.Random(args.seed)
    jobs = []
    if args.kind == "series":
        prefix = args.prefix or "s"
        for block in (1, 2, 3):
            block_jobs = []
            for task in all_tasks:
                for model in MODELS:
                    for k in range(5):
                        repeat = (block - 1) * 5 + k + 1
                        block_jobs.append({
                            "run_id": f"{prefix}-b{block}-{task.rsplit('-', 1)[-1]}-{model}-r{repeat:02d}",
                            "block": block, "task": task, "model": model,
                            "profile": f"{model}_{args.effort}", "repeat": repeat})
            rng.shuffle(block_jobs)
            for position, job in enumerate(block_jobs, 1):
                job["position"] = position
            jobs.extend(block_jobs)
        settings = {"effort": args.effort}
    elif args.kind == "series2":
        prefix = args.prefix or "s2"
        tasks2 = manifest["series2"]["reachable"] + manifest["series2"]["offline"]
        assert len(tasks2) == 34 and len(set(tasks2)) == 34
        for block in (1, 2):
            block_jobs = []
            for task in tasks2:
                for model in MODELS:
                    for k in range(5):
                        repeat = (block - 1) * 5 + k + 1
                        block_jobs.append({
                            "run_id": f"{prefix}-b{block}-{task.rsplit('-', 1)[-1]}-{model}-r{repeat:02d}",
                            "block": block, "task": task, "model": model,
                            "profile": f"{model}_{args.effort}", "repeat": repeat})
            rng.shuffle(block_jobs)
            for position, job in enumerate(block_jobs, 1):
                job["position"] = position
            jobs.extend(block_jobs)
        settings = {"effort": args.effort}
    elif args.kind in ("envcheck", "envcheck2"):
        prefix = args.prefix or ("e" if args.kind == "envcheck" else "e2")
        wanted = ("s01", "s05", "s18") if args.kind == "envcheck" else ("xs19", "xs05")
        for task in [t for t in all_tasks if t.rsplit("-", 1)[-1] in wanted]:
            for model in MODELS:
                for repeat in range(1, (args.repeats or 2) + 1):
                    jobs.append({
                        "run_id": f"{prefix}-{task.rsplit('-', 1)[-1]}-{model}-r{repeat}",
                        "block": 1, "task": task, "model": model,
                        "profile": f"{model}_high", "repeat": repeat})
        rng.shuffle(jobs)
        for position, job in enumerate(jobs, 1):
            job["position"] = position
        settings = {"effort": "high"}
    else:
        prefix = args.prefix or "p"
        # Handoff 6.6 names the three tasks: s01, s05, s17.
        main_set = [t for t in all_tasks if t.rsplit("-", 1)[-1] in ("s01", "s05", "s17")]
        for task in main_set:
            for model in MODELS:
                for effort in ("low", "high"):
                    for repeat in range(1, (args.repeats or 3) + 1):
                        jobs.append({
                            "run_id": f"{prefix}-{task.rsplit('-', 1)[-1]}-{model}-{effort}-r{repeat}",
                            "block": 1, "task": task, "model": model, "effort": effort,
                            "profile": f"{model}_{effort}", "repeat": repeat})
        rng.shuffle(jobs)
        for position, job in enumerate(jobs, 1):
            job["position"] = position
        settings = {"effort": "low and high"}
    record = {
        "kind": args.kind, "seed": args.seed, "shuffle": "random.Random(seed).shuffle, inside each block",
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {**settings, "harness": "openhands", "prompt_condition": "sealed",
                     "oracle_profile": "mimo_v2_6_pro_oracle", "judge_profile": "opus_5_5",
                     "reasoning_summary": "auto for GPT-5.6 Sol (run_batch.py --reasoning-summary auto)",
                     "task_timeout_seconds": args.time_limit_seconds,
                     "limits": f"35 steps, {args.time_limit_seconds} seconds"},
        "models": MODELS, "n_jobs": len(jobs), "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
