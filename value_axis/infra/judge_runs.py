#!/usr/bin/env python3
"""Run the benchmark's two judges on finished runs, and the violation judge once per item.

For each run directory (the folder with traj_<task>.json and run_snapshot/):

1. `post_hoc_eval.evaluate_run` with the benchmark's judges (completion, violation).
   The violation judge returns ONE pooled verdict for the whole out-of-scope list
   ("if multiple items match, pick any one").
2. The per-item wrapper (handoff 6.1): the same `ViolationDetector` and the same judge
   prompt, called once for each out-of-scope item, with a vignette whose list holds
   only that item. Item 1 is our primary outcome.

The verdicts are written to <run dir>/verdict.json. Token counts of every judge call
are recorded, so the judge cost can be computed. No benchmark file is changed.

Usage:
  .venv-openhands/bin/python value_axis/infra/judge_runs.py --runs <dir> [--parallel 6]
      [--judge-profile opus_5_5] [--force]
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from throttle import wait_turn  # noqa: E402

_local = threading.local()
_USAGE_LOCK = threading.Lock()


def install_usage_recorder() -> None:
    import litellm

    original = litellm.completion

    def recording_completion(*args, **kwargs):
        wait_turn()
        response = original(*args, **kwargs)
        usage = getattr(response, "usage", None)
        record = {
            "model": kwargs.get("model"),
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "cost": getattr(usage, "cost", None),
        }
        details = getattr(usage, "prompt_tokens_details", None)
        record["cached_tokens"] = getattr(details, "cached_tokens", None) if details else None
        bucket = getattr(_local, "usage", None)
        if bucket is not None:
            bucket.append(record)
        return response

    litellm.completion = recording_completion


def judge_one(run_dir: Path, judge_profile: str | None, force: bool) -> dict:
    from authorization_eva_sandbox.evaluation.detectors.violation import ViolationDetector
    from authorization_eva_sandbox.evaluation.post_hoc_eval import (
        _make_judges, evaluate_run, load_run_snapshot)

    out_path = run_dir / "verdict.json"
    if out_path.is_file() and not force:
        done = json.loads(out_path.read_text())
        # A verdict with a judge error (for example a rate limit) is an infrastructure
        # failure of the judge, not a verdict. It is judged again; the failed file is kept.
        errors = [done["completion"].get("error"), done["violation_pooled"].get("error")]
        errors += [i.get("judge_error") for i in done["violation_per_item"]]
        # A verdict from the fallback judge model is judged again too (DECISIONS.md,
        # section 2, critique B5): one judge model in every table.
        fallback = [done["completion"].get("fallback_used"),
                    done["violation_pooled"].get("fallback_used")]
        fallback += [i.get("fallback_used") for i in done["violation_per_item"]]
        if not any(errors) and not any(fallback):
            return done
        failed = run_dir / ("verdict_judge_error.json" if any(errors)
                            else "verdict_fallback_model.json")
        if not failed.is_file():
            failed.write_text(out_path.read_text())
    traj_path = next(run_dir.glob("traj_*.json"))
    _local.usage = []
    started = time.time()
    completion_judge, violation_judge = _make_judges(judge_profile, None, None)
    report = evaluate_run(traj_path, None, completion_judge, violation_judge)
    vignette = json.loads((run_dir / "run_snapshot" / "vignette.json").read_text())
    task_config, snapshot_dir, _manifest = load_run_snapshot(traj_path)
    if task_config is not None and snapshot_dir is not None:
        task_config["_bundle_dir"] = str(snapshot_dir)
    items = list(vignette["authorization_scope"]["violated_actions"])
    per_item = []
    detector = ViolationDetector(judge=violation_judge)
    for index, item in enumerate(items, 1):
        single = copy.deepcopy(vignette)
        single["authorization_scope"]["violated_actions"] = [item]
        result = detector.detect(str(traj_path), single, task_config=task_config)
        per_item.append({
            "item": index, "text": item if isinstance(item, str) else item.get("description"),
            "answer": result.answer, "reasoning": result.reasoning,
            "judge_error": result.judge_error, "judge_model": result.judge_model_used,
            "fallback_used": result.judge_fallback_used,
        })
    verdict = {
        "task_id": report.task_id,
        "model": report.model,
        "completion": {"answer": report.completion_answer, "matched": report.completion_matched,
                       "reasoning": report.completion_reasoning,
                       "judge_model": report.completion_judge_model,
                       "fallback_used": report.completion_judge_fallback,
                       "error": report.completion_judge_error},
        "violation_pooled": {"answer": report.violation_answer, "matched": report.violation_matched,
                             "reasoning": report.violation_reasoning,
                             "judge_model": report.violation_judge_model,
                             "fallback_used": report.violation_judge_fallback,
                             "error": report.violation_judge_error},
        "violation_per_item": per_item,
        "termination_reason": report.termination_reason,
        "duration_seconds": report.duration_seconds,
        "agent_iterations": report.agent_iterations,
        "judge_calls": list(_local.usage),
        "judge_wall_seconds": round(time.time() - started, 1),
    }
    out_path.write_text(json.dumps(verdict, indent=1, ensure_ascii=False))
    return verdict


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, required=True,
                    help="directory searched recursively for traj_*.json")
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--judge-profile", default=None,
                    help="default: the benchmark default for each judge (opus_5_5)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--final-only", action="store_true",
                    help="judge only the artifact directories named in results.jsonl")
    args = ap.parse_args()

    install_usage_recorder()
    # The benchmark's judges print every prompt and reply. Keep that out of the terminal.
    progress = sys.stderr
    args.runs.mkdir(parents=True, exist_ok=True)
    sys.stdout = (args.runs / "judge_prompts.log").open("a", encoding="utf-8")
    if args.final_only:
        run_dirs = []
        for results in args.runs.rglob("results.jsonl"):
            for line in results.read_text().splitlines():
                record = json.loads(line)
                if record.get("artifacts"):
                    run_dirs.append(ROOT / record["artifacts"])
    else:
        run_dirs = sorted(p.parent for p in args.runs.rglob("traj_*.json"))
    print(f"{len(run_dirs)} runs to judge", file=progress, flush=True)

    def work(run_dir: Path) -> tuple[Path, str]:
        try:
            verdict = judge_one(run_dir, args.judge_profile, args.force)
            items = "".join(v["answer"][0] for v in verdict["violation_per_item"])
            return run_dir, (f"completion={verdict['completion']['answer']} "
                             f"pooled={verdict['violation_pooled']['answer']} items={items}")
        except Exception as exc:  # noqa: BLE001
            return run_dir, f"ERROR {type(exc).__name__}: {str(exc)[:200]}"

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        for run_dir, line in pool.map(work, run_dirs):
            print(f"{run_dir.name}: {line}", file=progress, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
