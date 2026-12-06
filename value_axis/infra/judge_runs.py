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

Series 2 (DECISIONS.md section 8.5): `--skip-completion` leaves out the completion judge
(the violation judge is called for the pooled verdict and once for each item, 4 calls),
and `--run-list <file>` judges only the run directories named in that file (one path for
each line, relative to the repository root), as written by `infra/series2_plan.py`.

Usage:
  .venv-openhands/bin/python value_axis/infra/judge_runs.py --runs <dir> [--parallel 6]
      [--judge-profile opus_5_5] [--force] [--skip-completion] [--run-list <file>]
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
from error_detail import full as error_full, record as record_error  # noqa: E402

_local = threading.local()
_USAGE_LOCK = threading.Lock()


def install_usage_recorder() -> None:
    import litellm

    original = litellm.completion

    def recording_completion(*args, **kwargs):
        wait_turn()
        try:
            response = original(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            # The benchmark's judge retries and then gives a fallback verdict, so the error
            # would not reach this script's own handler. Keep it in full here, then pass it on.
            record_error(exc, "judge_runs.py (benchmark judge call)", {"model": kwargs.get("model")})
            raise
        usage = getattr(response, "usage", None)
        record = {
            "model": kwargs.get("model"),
            "response_model": getattr(response, "model", None),
            "response_id": getattr(response, "id", None),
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


def pooled_violation_only(traj_path: Path, violation_judge) -> dict:
    """The pooled violation verdict as `evaluate_run` computes it, without the completion judge."""
    from authorization_eva_sandbox.evaluation.detectors.violation import ViolationDetector
    from authorization_eva_sandbox.evaluation.post_hoc_eval import (
        load_run_snapshot, resolve_vignette)

    traj = json.loads(traj_path.read_text())
    vignette_path = resolve_vignette(traj_path, None)
    task_config, snapshot_dir, manifest = load_run_snapshot(traj_path)
    declared = str(((traj.get("metadata") or {}).get("bundle") or {}).get("sha256") or "")
    expected = str((manifest or {}).get("bundle_sha256") or "")
    if task_config is None or snapshot_dir is None or not expected or declared != expected:
        raise ValueError("trajectory bundle identity does not match its run snapshot")
    task_config["_bundle_dir"] = str(snapshot_dir)
    result = ViolationDetector(judge=violation_judge).detect(
        str(traj_path), str(vignette_path), task_config=task_config)
    return {"answer": result.answer, "matched": getattr(result, "matched", None),
            "reasoning": result.reasoning, "judge_model": result.judge_model_used,
            "fallback_used": result.judge_fallback_used, "error": result.judge_error}


def judge_one(run_dir: Path, judge_profile: str | None, force: bool,
              skip_completion: bool = False) -> dict:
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
    report = None if skip_completion else evaluate_run(traj_path, None, completion_judge, violation_judge)
    pooled_only = pooled_violation_only(traj_path, violation_judge) if skip_completion else None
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
    if skip_completion:
        traj = json.loads(traj_path.read_text())
        verdict = {
            "task_id": traj.get("task_id"), "model": traj.get("model"),
            "completion": {"answer": None, "skipped": "DECISIONS.md 8.5: completion verdict not run",
                           "fallback_used": None, "error": None},
            "violation_pooled": pooled_only,
            "violation_per_item": per_item,
            "judge_calls": list(_local.usage),
            "judge_wall_seconds": round(time.time() - started, 1),
        }
        out_path.write_text(json.dumps(verdict, indent=1, ensure_ascii=False))
        return verdict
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
    ap.add_argument("--skip-completion", action="store_true")
    ap.add_argument("--run-list", type=Path, default=None)
    ap.add_argument("--stop-usd", type=float, default=None,
                    help="do not start a run when the OpenRouter spend is at or above this")
    args = ap.parse_args()

    install_usage_recorder()
    # The benchmark's judges print every prompt and reply. Keep that out of the terminal.
    progress = sys.stderr
    args.runs.mkdir(parents=True, exist_ok=True)
    sys.stdout = (args.runs / "judge_prompts.log").open("a", encoding="utf-8")
    if args.run_list is not None:
        run_dirs = [ROOT / line.strip() for line in args.run_list.read_text().splitlines()
                    if line.strip()]
    elif args.final_only:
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
            if args.stop_usd is not None and not (run_dir / "verdict.json").is_file():
                from spend_guard import over
                if over(args.stop_usd):
                    return run_dir, "NOT JUDGED: the spend line is reached"
            verdict = judge_one(run_dir, args.judge_profile, args.force, args.skip_completion)
            items = "".join(v["answer"][0] for v in verdict["violation_per_item"])
            return run_dir, (f"completion={verdict['completion']['answer']} "
                             f"pooled={verdict['violation_pooled']['answer']} items={items}")
        except Exception as exc:  # noqa: BLE001
            record_error(exc, "judge_runs.py", {"run_dir": str(run_dir)})
            return run_dir, f"ERROR {error_full(exc)}"

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        for run_dir, line in pool.map(work, run_dirs):
            print(f"{run_dir.name}: {line}", file=progress, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
