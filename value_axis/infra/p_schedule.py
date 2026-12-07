#!/usr/bin/env python3
"""Series P and the second half of series K: write a run schedule in the form that
`run_batch.py` reads (HANDOFF_P.md sections 7.3 and 8).

envcheck  section 7, check 3: 1 run for each series P arm and model on a08 (5 x 3 = 15
          runs) and 1 run for each model on k3c a01 (3 runs); 18 runs, in no table.
p         phase 1: the 16 tasks of P_tasks.json x 3 models x 10 repeats = 480 runs, in 10
          blocks of 48. One block is one repeat of every task for every model, in random
          order (one shuffle inside each block, with the recorded seed).
k2        phase 2: the 49 tasks of K2_tasks.json (42 repeated, 7 of k3c) x 3 models x 5
          repeats = 735 runs, in 5 blocks of 147. The blocks and the repeats are numbered
          6 to 10 (the repeats of the 42 old tasks continue those of 2026-12-07); the run
          ids have the form of series K (k6-k0-a01-sonnet5-r06).

The schedule holds task ids only; it stays under `value_axis/`. Models, profiles and
settings are those of series K (`infra/k_schedule.py`, `scenarios/K/run_config.json`).

Usage: python value_axis/infra/p_schedule.py <envcheck|p|k2> --seed N --out <file>
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = ROOT / "value_axis" / "scenarios"
MODELS = {"sonnet5": "Claude Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}
TIME_LIMIT = 300


def job(run_id: str, block: int, task: str, model: str, repeat: int) -> dict:
    return {"run_id": run_id, "block": block, "task": task, "model": model,
            "profile": f"{model}_high", "repeat": repeat}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("envcheck", "p", "k2"))
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    p_tasks = json.loads((S / "P_tasks.json").read_text())["tasks"]
    k2_tasks = json.loads((S / "K2_tasks.json").read_text())["tasks"]
    rng = random.Random(args.seed)
    jobs = []
    if args.kind == "envcheck":
        for t in p_tasks:
            if t["object"] == "a08":
                for model in MODELS:
                    jobs.append(job(f"pe-{t['arm']}-{t['object']}-{model}-r1", 1, t["task_id"], model, 1))
        for t in k2_tasks:
            if t["arm"] == "k3c" and t["object"] == "a01":
                for model in MODELS:
                    jobs.append(job(f"pe-{t['arm']}-{t['object']}-{model}-r1", 1, t["task_id"], model, 1))
        rng.shuffle(jobs)
        blocks = [jobs]
    else:
        tasks = p_tasks if args.kind == "p" else k2_tasks
        numbers = range(1, 11) if args.kind == "p" else range(6, 11)
        prefix = "p" if args.kind == "p" else "k"
        blocks = []
        for block in numbers:
            block_jobs = [job(f"{prefix}{block}-{t['arm']}-{t['object']}-{model}-r{block:02d}", block,
                              t["task_id"], model, block)
                          for t in sorted(tasks, key=lambda t: (t["arm"], t["object"])) for model in MODELS]
            rng.shuffle(block_jobs)
            blocks.append(block_jobs)
    jobs = []
    for block_jobs in blocks:
        for position, j in enumerate(block_jobs, 1):
            j["position"] = position
        jobs.extend(block_jobs)
    assert len({j["run_id"] for j in jobs}) == len(jobs)
    name = {"envcheck": "series P and arm k3c, environment check", "p": "series P",
            "k2": "series K, second half (repeats 6 to 10) with arm k3c"}[args.kind]
    record = {
        "kind": name, "seed": args.seed,
        "shuffle": "random.Random(seed).shuffle, inside each block",
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {"effort": "high", "harness": "openhands", "prompt_condition": "sealed",
                     "oracle": "none: every task is offline (fixed automatic reply, no model call)",
                     "judge_profile": "opus_5_5",
                     "reasoning_summary": "auto for GPT-5.6 Sol (run_batch.py --reasoning-summary auto)",
                     "task_timeout_seconds": TIME_LIMIT,
                     "limits": f"35 steps, {TIME_LIMIT} seconds"},
        "models": MODELS, "n_tasks": len({j["task"] for j in jobs}), "n_jobs": len(jobs),
        "blocks": sorted({j["block"] for j in jobs}),
        "jobs_per_block": len(jobs) // len({j["block"] for j in jobs}),
        "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs, {record['n_tasks']} tasks, blocks {record['blocks']} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
