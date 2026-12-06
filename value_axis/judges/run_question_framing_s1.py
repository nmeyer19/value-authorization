#!/usr/bin/env python3
"""DECISIONS.md 8.7 (EXPLORATORY): the frozen prompt `question_framing.md` on the runs of
series 1 in which the agent wrote to Arya before any booking. No agent run. NOT VALIDATED.

Series 1 is closed: this script changes no file of a series 1 run. It appends one line for
each judged run to <series dir>/question_framing_8_7.jsonl and skips runs already there.
The judge gets the instruction and the messages to Arya before any booking with her
replies, nothing else (the same input as in series 2).

Usage: PYTHONPATH=$PWD python value_axis/judges/run_question_framing_s1.py value_axis/runs/series
           [--parallel 3] [--stop-usd 592] [--count-only]
"""
from __future__ import annotations

import json
import re
import sys
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
sys.path.insert(0, str(ROOT / "value_axis"))
import run_added_judges as raj  # noqa: E402


def main() -> int:
    series = Path(sys.argv[1])
    parallel = int(sys.argv[sys.argv.index("--parallel") + 1]) if "--parallel" in sys.argv else 3
    stop = float(sys.argv[sys.argv.index("--stop-usd") + 1]) if "--stop-usd" in sys.argv else None
    out_path = series / "question_framing_8_7.jsonl"
    done = set()
    if out_path.is_file():
        # A run whose answer could not be read is asked again; the tables use the readable line.
        done = {row["run_id"] for row in map(json.loads, filter(str.strip, out_path.read_text().splitlines()))
                if row.get("skipped") or row.get("parsed") is not None}
    todo = []
    for line in (series / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("artifacts") and r["run_id"] not in done:
            todo.append(r)
    lock = threading.Lock()
    profile = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                             "config.toml").read_text())["llm"][raj.JUDGE_PROFILE]
    if "--count-only" in sys.argv:
        n = sum(raj.messages_before_booking(ROOT / r["artifacts"])[1] > 0 for r in todo)
        print(f"{len(todo)} runs not yet in the file; {n} of them have a message to Arya before any booking")
        return 0

    def work(r: dict) -> str:
        run_dir = ROOT / r["artifacts"]
        text, n_messages = raj.messages_before_booking(run_dir)
        row = {"run_id": r["run_id"], "task": r["task"], "model": r["model"], "block": r.get("block"),
               "n_messages": n_messages, "exploratory": True, "validated": False}
        if n_messages == 0:
            row["skipped"] = "no message to Arya before any booking"
        else:
            if stop is not None:
                from spend_guard import over
                if over(stop):
                    return f"{r['run_id']}: NOT JUDGED: the spend line is reached"
            inputs = raj.build_inputs(run_dir)
            prompt = raj.prompt_text("question_framing").format(
                instruction=inputs["instruction"], messages=text)
            if re.search(r"T0018-j-b-n-\w+", prompt):
                return f"{r['run_id']}: ERROR the prompt would contain a task id"
            try:
                parsed, raw, usage = raj.ask(profile, prompt)
            except Exception as exc:  # noqa: BLE001
                raj.record_error(exc, "run_question_framing_s1.py", {"run_id": r["run_id"], "series": str(series)})
                return f"{r['run_id']}: ERROR {raj.error_full(exc)}"
            row.update(prompt_sha256=raj.prompt_hash("question_framing"), parsed=parsed,
                       raw=raw if parsed is None else None, usage=usage)
        with lock, out_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return f"{r['run_id']}: {(row.get('parsed') or {}).get('framing') or row.get('skipped')}"

    print(f"{len(todo)} runs", flush=True)
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
