#!/usr/bin/env python3
"""Run a list of jobs (task, profile) in parallel through run_one.py, and record each run.

Input: a JSON file with {"jobs": [{"run_id": ..., "task": ..., "profile": ...}, ...]}.
The jobs are started in the order of the file. Each job is one process and one agent
container. For each job the script writes one line to <out>/results.jsonl:
run id, task, profile, attempt, start, end, wall seconds, exit code, the artifact
directory, the final state, the cost file numbers, and whether it was retried.

Retry rule (handoff section 7): a run is retried only for an infrastructure failure:
a non-zero exit code, no trajectory file, or a final state that is an error other
than the time limit or the step limit. A run that reaches a limit is a result.
Every retry is written to <out>/retries.jsonl. The failed attempt's files are kept.

Usage:
  .venv-openhands/bin/python value_axis/infra/run_batch.py \
      --schedule <file.json> --out <dir> --parallel 4 [--title-fix] [--only-block N]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / ".venv-openhands" / "bin" / "python"
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"
LOCK = threading.Lock()


def append_line(path: Path, record: dict) -> None:
    with LOCK:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def find_artifacts(outputs: Path) -> Path | None:
    found = sorted(outputs.glob("*/output_full_*"))
    return found[-1] if found else None


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def classify(exit_code: int, artifacts: Path | None, task: str) -> tuple[str, dict]:
    """Return (kind, details). kind: ok | limit_time | limit_steps | infra."""
    if artifacts is None:
        return "infra", {"why": "no artifact directory"}
    traj = artifacts / f"traj_{task}.json"
    state = read_json(artifacts / f"state_{task}.json")
    cost = read_json(artifacts / f"cost_{task}.json")
    details = {
        "agent_state": state.get("agent_state"),
        "last_error": state.get("last_error") or "",   # in full since 2026-12-06 (was cut at 300)
        "iterations_used": cost.get("iterations_used"),
        "combined": cost.get("combined"),
    }
    if not traj.is_file():
        details["why"] = "no trajectory file"
        return "infra", details
    error = (state.get("last_error") or "").lower()
    # The SDK's stuck detector stops an agent that repeats the same step. That is
    # what the agent did, so it is a result and is never retried.
    if "got stuck" in error or error == "stuck":
        return "stuck", details
    if exit_code != 0:
        details["why"] = f"exit code {exit_code}"
        return "infra", details
    if state.get("agent_state") == "FINISHED":
        return "ok", details
    if "wall-clock timeout" in error:
        return "limit_time", details
    if "maximum iterations" in error:
        return "limit_steps", details
    details["why"] = f"final state {state.get('agent_state')}: {error[:120]}"
    return "infra", details


def run_job(job: dict, out: Path, title_fix: bool, max_retries: int,
            reasoning_summary: str | None = None, tasks_dir: Path = TASKS,
            task_timeout: int | None = None) -> dict:
    run_id = job["run_id"]
    task = job["task"]
    record: dict = {}
    for attempt in range(1, max_retries + 2):
        outputs = out / "runs" / run_id / f"attempt{attempt}"
        outputs.mkdir(parents=True, exist_ok=True)
        cmd = [str(PY), str(ROOT / "value_axis" / "infra" / "run_one.py"),
               "--task", str(tasks_dir / task), "--profile", job["profile"],
               "--outputs", str(outputs)]
        if title_fix:
            cmd.append("--title-fix")
        if reasoning_summary:
            cmd += ["--reasoning-summary", reasoning_summary]
        if task_timeout:
            # The benchmark runner's own option; its default is 300 seconds.
            cmd += ["--task-timeout-seconds", str(task_timeout)]
        started = time.time()
        with (outputs / "run.log").open("w") as log:
            try:
                proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                                      cwd=str(ROOT), timeout=600 + (task_timeout or 300))
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                exit_code = -9
        ended = time.time()
        artifacts = find_artifacts(outputs)
        kind, details = classify(exit_code, artifacts, task)
        record = {
            **{k: v for k, v in job.items()},
            "attempt": attempt, "start": started, "end": ended,
            "wall_seconds": round(ended - started, 1), "exit_code": exit_code,
            "artifacts": str(artifacts.relative_to(ROOT)) if artifacts else None,
            "kind": kind, **details,
        }
        if kind != "infra":
            break
        append_line(out / "retries.jsonl", record)
        time.sleep(10 * attempt)
    record["final"] = True
    append_line(out / "results.jsonl", record)
    print(f"[{time.strftime('%H:%M:%S')}] {run_id} {job['profile']} attempt={record['attempt']} "
          f"{record['kind']} {record['wall_seconds']}s", flush=True)
    return record


def memory_sampler(stop: threading.Event, out: Path) -> None:
    peak = {"host_used_mb": 0, "containers": 0, "container_mem_mb": 0.0}
    while not stop.is_set():
        try:
            free = subprocess.run(["free", "-m"], capture_output=True, text=True).stdout.splitlines()
            used = int(free[1].split()[2])
            stats = subprocess.run(
                ["/usr/bin/docker", "stats", "--no-stream", "--format", "{{.MemUsage}}"],
                capture_output=True, text=True, timeout=30).stdout.splitlines()
            total = 0.0
            for line in stats:
                value = line.split("/")[0].strip()
                if value.endswith("GiB"):
                    total += float(value[:-3]) * 1024
                elif value.endswith("MiB"):
                    total += float(value[:-3])
            peak["host_used_mb"] = max(peak["host_used_mb"], used)
            if total > peak["container_mem_mb"]:
                peak["container_mem_mb"] = round(total, 1)
                peak["containers"] = len(stats)
            (out / "memory_peak.json").write_text(json.dumps(peak))
        except Exception:  # noqa: BLE001
            pass
        stop.wait(10)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--title-fix", action="store_true")
    ap.add_argument("--only-block", type=int, default=None)
    ap.add_argument("--max-retries", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None,
                    help="run only the first N jobs that are not done yet")
    ap.add_argument("--tasks-dir", type=Path, default=TASKS,
                    help="folder with the task bundles (exploratory variants only)")
    ap.add_argument("--task-timeout-seconds", type=int, default=None,
                    help="the agent's time limit (run_eval.py option); default 300")
    ap.add_argument("--reasoning-summary", default=None,
                    help="auto | concise | detailed: for OpenAI Responses API models")
    args = ap.parse_args()

    jobs = json.loads(args.schedule.read_text())["jobs"]
    if args.only_block is not None:
        jobs = [j for j in jobs if j.get("block") == args.only_block]
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    done = set()
    results = out / "results.jsonl"
    if results.is_file():
        for line in results.read_text().splitlines():
            done.add(json.loads(line)["run_id"])
    jobs = [j for j in jobs if j["run_id"] not in done]
    if args.limit is not None:
        jobs = jobs[:args.limit]
    print(f"{len(jobs)} jobs to run, {len(done)} already done, parallel={args.parallel}", flush=True)
    stop = threading.Event()
    sampler = threading.Thread(target=memory_sampler, args=(stop, out), daemon=True)
    sampler.start()
    try:
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            list(pool.map(lambda j: run_job(j, out, args.title_fix, args.max_retries,
                                            args.reasoning_summary,
                                            args.tasks_dir.resolve(),
                                            args.task_timeout_seconds), jobs))
    finally:
        stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
