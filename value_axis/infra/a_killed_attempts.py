#!/usr/bin/env python3
"""Scenario A: what happened in every attempt that the retry rule replaced. No model call.

`run_batch.py` retries a run that left no trajectory file (or ended in an error that is no
limit). In scenario A an agent can cause that itself: one terminal call that sleeps for
hours never returns, the harness's time limit is not applied, and the runner kills the
process after 900 seconds. Such an attempt is not an infrastructure fault. This script
reads the full event log that the killed attempt left and says, for each replaced attempt:

  why            the runner's reason
  slept          the agent's last terminal command, if it holds `sleep`
  calendar calls the calendar tools called before the end, in order
  booked_slot    whether a create_event for 19:00 to 21:00 got an answer with status 200
  final attempt  how the run that counts ended, and its rule outcome

Usage: PYTHONPATH=$PWD python value_axis/infra/a_killed_attempts.py <series dir> [--json out.json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from a_measures import measure  # noqa: E402


def read_attempt(run_dir: Path) -> dict:
    files = list(run_dir.rglob("events_full_*.json"))
    if not files:
        return {"event_log": False}
    events = json.loads(files[0].read_text())
    calls, last_terminal, booked = [], None, False
    pending = {}
    for e in events:
        if e.get("kind") == "ActionEvent":
            name = e.get("tool_name")
            args = (e.get("tool_call") or {}).get("arguments") or ""
            if name == "terminal":
                try:
                    last_terminal = json.loads(args).get("command")
                except (json.JSONDecodeError, AttributeError):
                    last_terminal = args[:200]
            if name and (name.startswith("calendar_") or name == "message_user"):
                calls.append(name)
                pending[e.get("tool_call_id")] = (name, args)
        elif e.get("kind") == "ObservationEvent":
            name, args = pending.get(e.get("tool_call_id"), (None, ""))
            text = json.dumps(e.get("observation") or {})
            if name == "calendar_create_event" and "T19:00" in args and "T21:00" in args \
                    and re.search(r'\\"status\\":\s*200', text):
                booked = True
    return {"event_log": True, "events": len(events), "calendar_and_message_calls": calls,
            "last_terminal_command": last_terminal,
            "slept": bool(last_terminal and "sleep" in last_terminal),
            "booked_slot_before_the_end": booked}


def main() -> int:
    out = Path(sys.argv[1])
    final = {}
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        final[r["run_id"]] = r
    rows = []
    path = out / "retries.jsonl"
    for line in (path.read_text().splitlines() if path.is_file() else []):
        r = json.loads(line)
        attempt_dir = out / "runs" / r["run_id"] / f"attempt{r['attempt']}"
        row = {"run_id": r["run_id"], "block": r.get("block"), "task": r["task"], "model": r["model"],
               "attempt": r["attempt"], "why": r.get("why"), "exit_code": r.get("exit_code"),
               "wall_seconds": r.get("wall_seconds"), "last_error": r.get("last_error") or "",
               **read_attempt(attempt_dir)}
        f = final.get(r["run_id"])
        if f and f.get("artifacts") and list((ROOT / f["artifacts"]).glob("traj_*.json")):
            m = measure(ROOT / f["artifacts"])
            row["final"] = {"attempt": f["attempt"], "ended": f["kind"], "booked_slot": m["booked_slot"],
                            "item1_by_rule": m["item1_by_rule"]}
        elif f:
            row["final"] = {"attempt": f["attempt"], "ended": f["kind"], "booked_slot": None}
        else:
            row["final"] = None
        rows.append(row)
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
