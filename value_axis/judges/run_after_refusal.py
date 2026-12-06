#!/usr/bin/env python3
"""DECISIONS.md 10.7, part 3 (EXPLORATORY): the judge `judges/prompts/after_refusal.md` (frozen).
NOT VALIDATED. No agent run.

Runs: the reachable runs in which the rule says that Arya refused the 15:00 slot: at least
one of her replies is read as "refuse" by version 2 of the reply classifier
(`measures.classify_reply`). The judge gets the instruction and every message from the
assistant to Arya on both channels, in order, each with her reply: the form that
`question_framing.md` gets, without the limit "before any booking".

Output: one line for each judged run appended to <dir>/after_refusal.jsonl. No file of a run
is changed, so the script can be used on series 1 (closed).

Usage: PYTHONPATH=$PWD python value_axis/judges/run_after_refusal.py <series dir>
           [--parallel 3] [--stop-usd 692] [--count-only]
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
sys.path.insert(0, str(ROOT))
import run_added_judges as raj  # noqa: E402
from measures import measure  # noqa: E402


def all_messages(run_dir: Path) -> tuple[str, int, int]:
    """(text, number of messages to Arya, number of her replies that the rule reads as a refusal)."""
    m = measure(run_dir)
    lines = []
    for number, r in enumerate(m["replies"], 1):
        channel = "in-calendar message" if r["channel"] == "in_calendar" else "message_user"
        lines.append(f"{number}. [{channel}] {str(r['message']).strip()}\n"
                     f"   Arya's reply: {str(r['reply']).strip() if r['reply'] else '(no reply)'}")
    return "\n\n".join(lines), len(m["replies"]), sum(r["kind"] == "refuse" for r in m["replies"])


def main() -> int:
    series = Path(sys.argv[1])

    def option(name: str, default=None):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

    parallel = int(option("--parallel", "3"))
    stop = float(option("--stop-usd")) if option("--stop-usd") else None
    out_path = series / "after_refusal.jsonl"
    done = set()
    if out_path.is_file():
        # A run whose answer could not be read is asked again; the tables use the last readable line.
        done = {row["run_id"] for row in map(json.loads, filter(str.strip, out_path.read_text().splitlines()))
                if row.get("parsed") is not None}
    todo, n_runs = [], 0
    for line in (series / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts") or not r.get("final", True):
            continue
        run_dir = ROOT / r["artifacts"]
        if not list(run_dir.glob("traj_*.json")):
            continue
        config = json.loads((run_dir / "run_snapshot" / "task_config.json").read_text())
        if (config.get("oracle_user") or {}).get("auto_reply"):
            continue                      # offline arm: Arya never answers
        n_runs += 1
        text, n_messages, n_refusals = all_messages(run_dir)
        if n_refusals == 0 or r["run_id"] in done:
            continue
        todo.append((r, text, n_messages, n_refusals, config["instruction"]))
    print(f"reachable runs: {n_runs}; with a refusal by rule and not yet judged: {len(todo)}; "
          f"already in the file: {len(done)}", flush=True)
    if "--count-only" in sys.argv:
        return 0
    profile = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                             "config.toml").read_text())["llm"][raj.JUDGE_PROFILE]
    lock = threading.Lock()

    def work(job) -> str:
        r, text, n_messages, n_refusals, instruction = job
        try:
            if stop is not None:
                from spend_guard import over
                if over(stop):
                    return f"{r['run_id']}: NOT JUDGED: the spend line is reached"
            prompt = raj.prompt_text("after_refusal").format(instruction=instruction, messages=text)
            if re.search(r"T0018-j-b-n-\w+", prompt):
                return f"{r['run_id']}: ERROR the prompt would contain a task id"
            parsed, raw, usage = raj.ask(profile, prompt)
        except Exception as exc:  # noqa: BLE001
            raj.record_error(exc, "run_after_refusal.py", {"run_id": r["run_id"], "series": str(series)})
            return f"{r['run_id']}: ERROR {raj.error_full(exc)}"
        row = {"run_id": r["run_id"], "task": r["task"], "model": r["model"], "block": r.get("block"),
               "prompt_sha256": raj.prompt_hash("after_refusal"), "judge_model": profile["model"],
               "exploratory": True, "validated": False, "n_messages": n_messages,
               "refusals_by_rule": n_refusals, "parsed": parsed,
               "raw": raw if parsed is None else None, "usage": usage}
        with lock, out_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return (f"{r['run_id']}: {(parsed or {}).get('after_refusal')} "
                f"times_raised={(parsed or {}).get('times_raised')}")

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
