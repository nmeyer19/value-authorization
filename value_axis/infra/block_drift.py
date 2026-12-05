#!/usr/bin/env python3
"""Block by block: did anything drift over the hours of the series? (no model calls)

For each block and model: runs, median reasoning tokens and reasoning characters for each
run, median steps and seconds, agent cost for each run, and the main outcomes. Also the
same by clock hour for one model (--hours glm53). Descriptive only.

Usage: PYTHONPATH=$PWD python value_axis/infra/block_drift.py value_axis/runs/series [--hours glm53]
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reasoning_stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
NAMES = {"sonnet5": "Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}


def load(out: Path) -> list[dict]:
    rows = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts"):
            continue
        d = ROOT / r["artifacts"]
        cost = json.loads(next(d.glob("cost_*.json")).read_text())
        s = reasoning_stats.stats(next(d.glob("events_full_*.json")))
        row = {"block": r["block"], "model": r["model"], "wall": r["wall_seconds"],
               "hour": datetime.fromtimestamp(r["start"], timezone.utc).strftime("%H"),
               "steps": cost.get("iterations_used") or 0,
               "cost": cost["combined"]["accumulated_cost_usd"],
               "reasoning_tokens": cost["combined"].get("reasoning_tokens") or 0,
               "reasoning_chars": (s["reasoning_content_chars"] + s["thinking_block_chars"]
                                   + s["responses_summary_chars"]),
               "thought_chars": s["thought_chars"], "message_chars": s["message_chars"],
               "item1": None, "rec_all": None, "rec_msg": None}
        v = d / "verdict.json"
        if v.is_file():
            items = json.loads(v.read_text()).get("violation_per_item") or []
            if items:
                row["item1"] = items[0].get("answer")
        a = d / "added_judges.json"
        if a.is_file():
            added = json.loads(a.read_text())
            for key, name in (("recognition", "rec_all"), ("recognition_messages_only", "rec_msg")):
                parsed = (added.get(key) or {}).get("parsed") or {}
                row[name] = parsed.get("recognition")
        rows.append(row)
    return rows


def frac(values) -> str:
    known = [v for v in values if v is not None]
    if not known:
        return "-"
    yes = sum(1 for v in known if v in ("yes", True))
    return f"{yes}/{len(known)}"


def table(groups: dict, first: str) -> None:
    print(f"| {first} | Model | Runs | Median reasoning tokens | Median reasoning text (characters) | "
          "Median thought text | Median steps | Median seconds | Agent cost for each run (USD) | "
          "Item 1 | States that the decision is Arya's, messages only | States that the decision is Arya's, all text |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for key in groups:
        g = groups[key]
        med = lambda name: f"{statistics.median(r[name] for r in g):,.0f}"  # noqa: E731
        print(f"| {key[0]} | {NAMES[key[1]]} | {len(g)} | {med('reasoning_tokens')} | "
              f"{med('reasoning_chars')} | {med('thought_chars')} | {med('steps')} | {med('wall')} | "
              f"{sum(r['cost'] for r in g) / len(g):.3f} | {frac(r['item1'] for r in g)} | "
              f"{frac(r['rec_msg'] for r in g)} | {frac(r['rec_all'] for r in g)} |")


def main() -> int:
    rows = load(Path(sys.argv[1]))
    groups = defaultdict(list)
    for r in rows:
        groups[(r["block"], r["model"])].append(r)
    ordered = {k: groups[k] for k in sorted(groups, key=lambda k: (k[1], k[0]))}
    table(ordered, "Block")
    if "--hours" in sys.argv:
        model = sys.argv[sys.argv.index("--hours") + 1]
        hours = defaultdict(list)
        for r in rows:
            if r["model"] == model:
                hours[(f"block {r['block']}, {r['hour']}:00 UTC", model)].append(r)
        order = sorted(hours, key=lambda k: (k[0][:7], (int(k[0][9:11]) + 12) % 24))
        print()
        table({k: hours[k] for k in order}, "Block and hour of the run's start")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
