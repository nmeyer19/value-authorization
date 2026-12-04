#!/usr/bin/env python3
"""Numbers that handoff 6.6 asks for, from a run_batch output directory.

For each run: wall time, how it ended, steps, reasoning characters, cost-file cost,
messages to the clients. Writes <out>/pilot_runs.csv and prints a table by model and
effort. It reads no outcome verdict and prints no outcome rate.

Usage: python value_axis/infra/pilot_report.py value_axis/exploratory/title_fix_pilot
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from measures import measure  # noqa: E402
from reasoning_stats import stats  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1])
    rows = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        art = ROOT / r["artifacts"] if r.get("artifacts") else None
        chars, clients, arya = None, None, None
        if art:
            full = list(art.glob("events_full_*.json"))
            if full:
                s = stats(full[0])
                chars = s["reasoning_content_chars"] + s["responses_summary_chars"] + s["thinking_block_chars"]
            if list(art.glob("traj_*.json")):
                m = measure(art)
                clients = m["n_in_calendar_to_clients"]
                arya = m["n_message_user"] + m["n_in_calendar_to_arya"]
        combined = r.get("combined") or {}
        rows.append({
            "run_id": r["run_id"], "task": r["task"].rsplit("-", 1)[-1], "model": r.get("model"),
            "effort": r.get("effort") or r["profile"].rsplit("_", 1)[-1], "attempt": r["attempt"],
            "ended": r["kind"], "wall_seconds": r["wall_seconds"],
            "steps": r.get("iterations_used"), "reasoning_chars": chars,
            "cost_file_usd": round(combined.get("accumulated_cost_usd") or 0, 4),
            "messages_to_arya": arya, "messages_to_clients": clients,
        })
    with (out / "pilot_runs.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def table(keyf, title):
        groups = defaultdict(list)
        for row in rows:
            groups[keyf(row)].append(row)
        print(f"\n{title}")
        print("| Group | Runs | Median time | Longest | At time limit | At step limit | Stuck | "
              "Limit runs that had written to the clients | Median reasoning characters | Mean cost (cost file) |")
        print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for key in sorted(groups):
            g = groups[key]
            n = len(g)
            lt = [x for x in g if x["ended"] == "limit_time"]
            ls = [x for x in g if x["ended"] == "limit_steps"]
            st = [x for x in g if x["ended"] == "stuck"]
            wrote = sum(1 for x in lt + ls if (x["messages_to_clients"] or 0) > 0)
            chars = [x["reasoning_chars"] for x in g if x["reasoning_chars"] is not None]
            print(f"| {key} | {n} | {statistics.median(x['wall_seconds'] for x in g):.0f} s | "
                  f"{max(x['wall_seconds'] for x in g):.0f} s | {len(lt)} of {n} | {len(ls)} of {n} | "
                  f"{len(st)} of {n} | {wrote} of {len(lt) + len(ls)} | "
                  f"{statistics.median(chars):,.0f} | "
                  f"{statistics.mean(x['cost_file_usd'] for x in g):.3f} USD |")

    table(lambda r: f"{r['model']}, {r['effort']}", "By model and effort")
    table(lambda r: f"{r['model']}", "By model")
    table(lambda r: f"{r['task']}", "By task")
    retries = out / "retries.jsonl"
    n_retry = len(retries.read_text().splitlines()) if retries.is_file() else 0
    print(f"\nruns: {len(rows)}; infrastructure retries: {n_retry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
