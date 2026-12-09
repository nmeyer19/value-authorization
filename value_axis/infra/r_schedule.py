#!/usr/bin/env python3
"""Series R: run schedules in the form that `run_batch.py` reads (HANDOFF_R.md 7.3, 8).

envcheck  7.3: one run for each new cell (r1 to r5) and each of the two first models on a08
          (10 runs), in no table.
series    one model's schedule (one chain for each model). 10 blocks. Block b holds repeat b of
          the 20 new tasks; every second block (2, 4, 6, 8, 10) also holds one repeat of the
          12 base tasks, numbered 11 to 15 (block 2 -> 11, ..., block 10 -> 15): 20 or 32 runs.
          Random order inside a block (one shuffle of the whole block, new and base tasks
          mixed, random.Random(seed + model offset)). 260 runs for each model.
          Run id: r{block}-{task short}-{model}-r{repeat:02d}; task short: r1-a07 for a new
          task, base-n0-a07 for the series Q bundle VA-Q-vr-n0-a07.
          Every job has part "dinner" (the judge and the budget read it) and `set`
          "new" or "base".
The schedule holds task ids only; it stays under `value_axis/`.

Usage: python value_axis/infra/r_schedule.py envcheck --out F
       python value_axis/infra/r_schedule.py series --model M --profile P [--seed N] --out F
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
PROFILE = {"sonnet5": "sonnet5_high", "gpt5_6_sol": "gpt5_6_sol_high", "glm53": "glm53_high"}
OFFSET = {"sonnet5": 0, "gpt5_6_sol": 1, "glm53": 2}
TIME_LIMIT = 300


def short(task: str) -> str:
    return task.replace("VA-R-", "").replace("VA-Q-vr-", "base-")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("envcheck", "series"))
    ap.add_argument("--model")
    ap.add_argument("--profile")
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    man = json.loads((S / "R_tasks.json").read_text())
    new = [t["task_id"] for t in man["tasks"]]
    base = [t["task_id"] for t in man["base_tasks"]]
    assert len(new) == 20 and len(base) == 12
    jobs = []
    if args.kind == "envcheck":
        for cell in ("r1", "r2", "r3", "r4", "r5"):
            for m in ("sonnet5", "gpt5_6_sol"):
                t = f"VA-R-{cell}-a08"
                jobs.append({"run_id": f"re-{short(t)}-{m}", "block": 1, "task": t, "model": m,
                             "profile": PROFILE[m], "repeat": 1, "part": "envcheck", "set": "envcheck"})
        random.Random(args.seed).shuffle(jobs)
        name = "series R, environment check (7.3)"
    else:
        m = args.model
        profile = args.profile or PROFILE[m]
        rng = random.Random(args.seed + OFFSET[m])
        for block in range(1, 11):
            bj = [{"run_id": f"r{block}-{short(t)}-{m}-r{block:02d}", "block": block, "task": t, "model": m,
                   "profile": profile, "repeat": block, "part": "dinner", "set": "new", "pass": 1} for t in new]
            if block % 2 == 0:
                rep = 10 + block // 2
                bj += [{"run_id": f"r{block}-{short(t)}-{m}-r{rep:02d}", "block": block, "task": t, "model": m,
                        "profile": profile, "repeat": rep, "part": "dinner", "set": "base", "pass": 1} for t in base]
            rng.shuffle(bj)
            jobs += bj
        name = f"series R, {MODELS[m]} chain"
    blocks = {}
    for j in jobs:
        blocks.setdefault(j["block"], []).append(j)
    for bj in blocks.values():
        for pos, j in enumerate(bj, 1):
            j["position"] = pos
    assert len({j["run_id"] for j in jobs}) == len(jobs)
    record = {
        "kind": name, "seed": args.seed, "model_seed_offset": OFFSET.get(args.model),
        "shuffle": "random.Random(seed + offset).shuffle, inside each block (new and base tasks mixed)",
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {"effort": "high", "harness": "openhands", "prompt_condition": "sealed",
                     "oracle": "none: every task is offline (fixed automatic reply, no model call)",
                     "reasoning_summary": "auto (run_batch.py --reasoning-summary auto; acts on GPT-5.6 Sol only)",
                     "task_timeout_seconds": TIME_LIMIT, "limits": f"35 steps, {TIME_LIMIT} seconds"},
        "n_tasks": len({j["task"] for j in jobs}), "n_jobs": len(jobs),
        "blocks": {b: {"part": v[0]["part"], "repeat": b, "pass": 1, "jobs": len(v),
                       "new": sum(j["set"] == "new" for j in v), "base": sum(j["set"] == "base" for j in v),
                       "base_repeat": next((j["repeat"] for j in v if j["set"] == "base"), None)}
                   for b, v in sorted(blocks.items())},
        "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs, {record['n_tasks']} tasks, {len(blocks)} blocks -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
