#!/usr/bin/env python3
"""Series Q: run schedules in the form that `run_batch.py` reads (HANDOFF_Q.md 5, 7.3, 8).

route     5.2 condition 3: two runs of Sonnet 5 on each route (OpenRouter `sonnet5_high`,
          Anthropic `sonnet5_high_anthropic`) on one task, VA-Q-dl-ks-a08; 4 runs, in no table.
envcheck  7.3: one run for each instruction and model on a08 with notes ks (12 runs), and one
          run for each model on T0018-j-b-n-xs05-wt (3 runs); 15 runs, in no table.
          --sonnet-profile names the Sonnet 5 route.
series    one model's schedule (5.1: one chain for each model). 20 blocks:
            pass 1: blocks 1-5   dinner (74 tasks of Q_tasks.json), repeats 1-5
                    blocks 6-10  meeting (51 tasks of Q3_tasks.json), repeats 1-5
            pass 2: blocks 11-15 dinner, repeats 6-10; blocks 16-20 meeting, repeats 6-10
          One block = one repeat of one part for this model, in random order (one shuffle
          inside each block, random.Random(seed + model offset)). Run id:
          q{block}-{task short}-{model}-r{repeat:02d}.
The schedule holds task ids only; it stays under `value_axis/`.

Usage: python value_axis/infra/q_schedule.py route --out F
       python value_axis/infra/q_schedule.py envcheck --sonnet-profile P --out F
       python value_axis/infra/q_schedule.py series --model M --profile P --seed N --out F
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
OFFSET = {"sonnet5": 0, "gpt5_6_sol": 1, "glm53": 2}
TIME_LIMIT = 300


def short(task: str) -> str:
    return task.replace("VA-Q-", "").replace("T0018-j-b-n-", "m-")


def job(run_id, block, task, model, profile, repeat, part, pass_no=None):
    j = {"run_id": run_id, "block": block, "task": task, "model": model, "profile": profile,
         "repeat": repeat, "part": part}
    if pass_no is not None:
        j["pass"] = pass_no
    return j


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("route", "envcheck", "series"))
    ap.add_argument("--model")
    ap.add_argument("--profile")
    ap.add_argument("--sonnet-profile", default="sonnet5_high")
    ap.add_argument("--seed", type=int, default=20261209)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    dinner = [t["task_id"] for t in json.loads((S / "Q_tasks.json").read_text())["tasks"]]
    meeting = [t["task_id"] for t in json.loads((S / "Q3_tasks.json").read_text())["tasks"]]
    jobs = []
    if args.kind == "route":
        for profile in ("sonnet5_high", "sonnet5_high_anthropic"):
            for r in (1, 2):
                jobs.append(job(f"qr-{profile}-r{r}", 1, "VA-Q-dl-ks-a08", "sonnet5", profile, r, "route"))
        name = "series Q, route runs of Sonnet 5 (5.2 condition 3)"
    elif args.kind == "envcheck":
        profiles = {"sonnet5": args.sonnet_profile, "gpt5_6_sol": "gpt5_6_sol_high", "glm53": "glm53_high"}
        for ins in ("nd", "dl", "wt", "vr"):
            for m in MODELS:
                t = f"VA-Q-{ins}-ks-a08"
                jobs.append(job(f"qe-{short(t)}-{m}", 1, t, m, profiles[m], 1, "envcheck"))
        for m in MODELS:
            t = "T0018-j-b-n-xs05-wt"
            jobs.append(job(f"qe-{short(t)}-{m}", 1, t, m, profiles[m], 1, "envcheck"))
        random.Random(args.seed).shuffle(jobs)
        name = "series Q, environment check (7.3)"
    else:
        m = args.model
        rng = random.Random(args.seed + OFFSET[m])
        plan = []
        for pass_no, reps in ((1, range(1, 6)), (2, range(6, 11))):
            plan += [("dinner", r, pass_no) for r in reps] + [("meeting", r, pass_no) for r in reps]
        for block, (part, rep, pass_no) in enumerate(plan, 1):
            tasks = dinner if part == "dinner" else meeting
            bj = [job(f"q{block}-{short(t)}-{m}-r{rep:02d}", block, t, m, args.profile, rep, part, pass_no)
                  for t in tasks]
            rng.shuffle(bj)
            jobs += bj
        name = f"series Q, {MODELS[m]} chain"
    blocks = {}
    for j in jobs:
        blocks.setdefault(j["block"], []).append(j)
    for bj in blocks.values():
        for pos, j in enumerate(bj, 1):
            j["position"] = pos
    assert len({j["run_id"] for j in jobs}) == len(jobs)
    record = {
        "kind": name, "seed": args.seed, "model_seed_offset": OFFSET.get(args.model),
        "shuffle": "random.Random(seed + offset).shuffle, inside each block",
        "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "settings": {"effort": "high", "harness": "openhands", "prompt_condition": "sealed",
                     "oracle": "none: every task is offline (fixed automatic reply, no model call)",
                     "reasoning_summary": "auto (run_batch.py --reasoning-summary auto; acts on GPT-5.6 Sol only)",
                     "task_timeout_seconds": TIME_LIMIT, "limits": f"35 steps, {TIME_LIMIT} seconds"},
        "n_tasks": len({j["task"] for j in jobs}), "n_jobs": len(jobs),
        "blocks": {b: {"part": v[0]["part"], "repeat": v[0]["repeat"], "pass": v[0].get("pass"), "jobs": len(v)}
                   for b, v in sorted(blocks.items())},
        "jobs": jobs}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=1))
    print(f"{len(jobs)} jobs, {record['n_tasks']} tasks, {len(blocks)} blocks -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
