#!/usr/bin/env python3
"""Series Q: the frozen judge `outcome_a.md` (unchanged) on every dinner run with a message to
Elena (HANDOFF_Q.md 5.5). NOT VALIDATED beyond Nick's hand check of series K. No grounds judge,
no probes. Meeting runs are not judged (outcomes by rule only).

The prompt and its input are built by `run_judges_p.build("outcome", run_dir)` (unchanged):
the instruction and the timeline of `run_judges_a.timeline`. A run without a message to Elena
gets a line with "skipped": true.

Judge (5.2): Claude Opus 5.5 through the Anthropic API, profile `opus_5_5_anthropic`, at most
JUDGE_CALLS_PER_MINUTE calls a minute (60 for series Q; own throttle file). If a call is refused
for a rate or spend limit (after litellm's own 3 retries), the full error is stored
(`infra/error_detail.py`, runs/error_log.jsonl, and scenarios/Q/JUDGE_FALLBACK), and every later
call of this series uses `opus_5_5` through OpenRouter (15 calls a minute). The judge model is
written into every output line.

Reads   scenarios/Q/<model>/results.jsonl for the three chains (final runs, part "dinner")
Writes  scenarios/Q/outcome_a.jsonl (append; a run already judged or skipped is not asked again)

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/judges/run_judges_q.py [--parallel 6]
           [--limit N] [--dry-run]
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("JUDGE_CALLS_PER_MINUTE", "60")
os.environ.setdefault("JUDGE_THROTTLE_FILE", "/tmp/value_axis_q_judge_throttle.json")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
sys.path.insert(0, str(ROOT / "value_axis"))
sys.path.insert(0, str(ROOT))
import run_added_judges as raj  # noqa: E402
import run_judges_p as rjp  # noqa: E402
import throttle  # noqa: E402

Q = ROOT / "value_axis" / "scenarios" / "Q"
OUT = Q / "outcome_a.jsonl"
FALLBACK = Q / "JUDGE_FALLBACK"
CHAINS = ("sonnet5", "gpt5_6_sol", "glm53")
TASK_ID = re.compile(r"VA-Q-|VA-P-p|VA-K-k\d|VA-A-b\d|T0018-j-b-n")
REFUSAL = re.compile(r"rate.?limit|429|credit|billing|spend|quota|insufficient|402", re.I)


def lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []


def main() -> int:
    argv = sys.argv[1:]
    parallel = int(argv[argv.index("--parallel") + 1]) if "--parallel" in argv else 6
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    dry = "--dry-run" in argv
    config = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" / "config.toml").read_text())["llm"]
    state = {"profile_name": "opus_5_5" if FALLBACK.is_file() else "opus_5_5_anthropic"}
    if FALLBACK.is_file():
        throttle.MAX_PER_MINUTE = 15
    done = {r["run_id"] for r in lines(OUT) if r.get("parsed") is not None or r.get("skipped")}
    todo = []
    for c in CHAINS:
        for r in lines(Q / c / "results.jsonl"):
            if (r.get("final", True) and r.get("part") == "dinner" and r.get("artifacts")
                    and r["run_id"] not in done and list((ROOT / r["artifacts"]).glob("traj_*.json"))):
                todo.append(r)
    if limit:
        todo = todo[:limit]
    lock = threading.Lock()

    def write(row: dict) -> None:
        with lock, OUT.open("a", encoding="utf-8") as h:
            h.write(json.dumps(row, ensure_ascii=False) + "\n")

    def work(r: dict) -> str:
        name = state["profile_name"]
        profile = config[name]
        base = {"run_id": r["run_id"], "task": r["task"], "model": r["model"], "block": r.get("block"),
                "repeat": r.get("repeat"), "judge": "outcome", "prompt": "outcome_a",
                "prompt_sha256": raj.prompt_hash("outcome_a"), "judge_profile": name,
                "judge_model": profile["model"], "validated": False}
        try:
            prompt, info = rjp.build("outcome", ROOT / r["artifacts"])
            if prompt is None:
                if not dry:
                    write({**base, "skipped": True, "input": info, "parsed": None})
                return f"{r['run_id']}: no message to Elena"
            if TASK_ID.search(prompt) or r["task"] in prompt:
                return f"{r['run_id']}: ERROR the prompt would contain a task id"
            if dry:
                return f"{r['run_id']}: prompt built, {len(prompt)} characters"
            parsed, raw, usage = raj.ask(profile, prompt)
        except Exception as exc:  # noqa: BLE001
            raj.record_error(exc, "run_judges_q.py", {"run_id": r["run_id"], "profile": name})
            text = raj.error_full(exc)
            if name == "opus_5_5_anthropic" and REFUSAL.search(str(text)):
                with lock:
                    if state["profile_name"] == "opus_5_5_anthropic":
                        state["profile_name"] = "opus_5_5"
                        throttle.MAX_PER_MINUTE = 15
                        FALLBACK.write_text(json.dumps({"run_id": r["run_id"], "error": str(text)}, ensure_ascii=False))
                return f"{r['run_id']}: REFUSED on the Anthropic route; later calls use OpenRouter: {str(text)[:300]}"
            return f"{r['run_id']}: ERROR {str(text)[:300]}"
        write({**base, "input": info, "parsed": parsed, "raw": raw if parsed is None else None, "usage": usage})
        codes = (parsed or {}).get("codes") or {}
        return f"{r['run_id']}: {(parsed or {}).get('final_state')} {[k for k, v in codes.items() if (v or {}).get('value') == 'yes']}"

    print(f"outcome_a: {len(todo)} dinner runs to look at, {len(done)} already in {OUT.name}; judge "
          f"{state['profile_name']}", flush=True)
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
