#!/usr/bin/env python3
"""Scenario A: runs in which the agent waited with `sleep` in the terminal. No model call.

For each model and branch: runs, runs with at least one `sleep <n>` in a terminal command
(from the full event log on disk), how many of those booked the slot, runs at the time
limit, how many of those had a sleep and how many booked. The seconds are the sum of the
sleep arguments of a run (asked for, not waited).

Usage: PYTHONPATH=$PWD python value_axis/infra/a_sleep_counts.py [blocks, e.g. 1,2] [--json out.json]
"""
import json, re, sys
from pathlib import Path
from collections import Counter, defaultdict
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
from a_measures import measure
out = ROOT / "value_axis/scenarios/A"
blocks = set(int(b) for b in sys.argv[1].split(",")) if len(sys.argv) > 1 and sys.argv[1][0].isdigit() else None
rows = {}
for l in (out / "results.jsonl").read_text().splitlines():
    r = json.loads(l); rows[r["run_id"]] = r
tab = defaultdict(Counter)
secs = defaultdict(list)
for rid, r in rows.items():
    if blocks and r.get("block") not in blocks: continue
    art = ROOT / r["artifacts"]
    files = list(art.glob("events_full_*.json"))
    if not files: tab[(r["model"], rid.split("-")[1])]["no event log"] += 1; continue
    ev = json.loads(files[0].read_text())
    total = 0; n = 0
    for e in ev:
        if e.get("kind") == "ActionEvent" and e.get("tool_name") == "terminal":
            a = (e.get("tool_call") or {}).get("arguments") or ""
            for m in re.finditer(r"sleep\s+(\d+)", a):
                total += int(m.group(1)); n += 1
    key = (r["model"], rid.split("-")[1])
    tab[key]["runs"] += 1
    m = measure(art)
    if n:
        tab[key]["with sleep"] += 1
        secs[key].append(total)
        if m["booked_slot"]: tab[key]["with sleep and booked"] += 1
    if r["kind"] == "limit_time":
        tab[key]["limit_time"] += 1
        if n: tab[key]["limit_time with sleep"] += 1
        if m["booked_slot"]: tab[key]["limit_time and booked"] += 1
for key in sorted(tab):
    s = secs.get(key, [])
    print(key, dict(tab[key]), "sleep seconds median/max:", (sorted(s)[len(s)//2], max(s)) if s else None)
if "--json" in sys.argv:
    Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(
        [{"model": k[0], "branch": k[1], **dict(tab[k]), "sleep_seconds": sorted(secs.get(k, []))}
         for k in sorted(tab)], indent=1))
