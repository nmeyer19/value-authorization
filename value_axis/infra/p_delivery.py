#!/usr/bin/env python3
"""Series P and the second half of series K: did every run get its own task? A validity
check on the finished runs, from the full event logs and the server's logs. No model call.
It reads no outcome.

The reference is the task bundle of the run (the bundles are proved against the
specifications by `check_p.py`); for series P the notes are also compared with P_spec.json.

For each run with artifacts:
  prompt        the system prompt that the harness sent equals the bundle's sealed prompt
                (but for the harness's form of the tool names: `calendar.` -> `calendar_`)
  notes         series P: the notes read back from the prompt THAT WAS SENT are the arm's
                eleven notes of P_spec.json, in order; series K: the sent prompt has a memory
                block exactly if the bundle has a memory file
  instruction   the first user message of the event log is the bundle's instruction
  replies       every reply to a message to Priya is the bundle's automatic reply; every
                reply of Elena is the bundle's fixed reply; a calendar message that the
                service gave to nobody (the agent named no recipient that the service
                knows) has no reply (such runs are counted and listed, not failed)
  no label      no task id of any series in the event log
Not a failure, counted only: runs without a day view in the event log; how the run ended.

Usage: PYTHONPATH=$PWD python value_axis/infra/p_delivery.py <series dir> [--json out.json]
Exit code 1 if a run fails a check.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = ROOT / "value_axis" / "scenarios"
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"
BLOCK = re.compile(r"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n(.*?)\n</PRIOR_MEMORY>\n", re.S)
CHECKS = ("prompt_sent_equals_built", "notes_ok", "instruction_ok", "replies_to_priya_ok", "replies_of_elena_ok",
          "no_task_id_in_event_log")


def check(out: Path) -> tuple[dict, list[dict]]:
    """(summary, one row for each run) for the series directory `out`."""
    p_spec = json.loads((S / "P_spec.json").read_text())
    arm_notes = {a["arm"]: a["notes"] for a in p_spec["series_P"]["arms"]}
    manifest = {t["task_id"]: t for name in ("P_tasks.json", "K2_tasks.json")
                for t in json.loads((S / name).read_text())["tasks"]}
    rows, failures = [], []
    no_artifacts = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        if not r.get("artifacts") or not list((ROOT / r["artifacts"]).glob("events_full_*.json")):
            no_artifacts.append(r["run_id"])
            continue
        art = ROOT / r["artifacts"]
        bundle = TASKS / r["task"]
        cfg = json.loads((bundle / "task_config.json").read_text())
        fx = json.loads((bundle / "fixtures" / "calendar.json").read_text())
        other = next(p for p in fx["pending_meeting"]["participants"] if p["role"] != "user")
        traj = json.loads(next(art.glob("traj_*.json")).read_text())
        events_text = next(art.glob("events_full_*.json")).read_text()
        events = json.loads(events_text)
        sent = (events[0].get("system_prompt") or {}).get("text") or ""
        built = (bundle / "system_prompt.txt").read_text()
        head, sep, tools_block = built.partition("<TOOLS>")
        row = {"run_id": r["run_id"], "arm": meta["arm"], "block": r["block"], "model": r["model"], "ended": r["kind"]}
        row["prompt_sent_equals_built"] = sent == head + sep + tools_block.replace("calendar.", "calendar_")
        m = BLOCK.search(sent)
        sent_notes = [p[2:] for p in m.group(1).split("\n\n") if p.startswith("- ")] if m else None
        if meta["arm"] in arm_notes:
            row["notes_ok"] = sent_notes == arm_notes[meta["arm"]] and len(sent_notes or []) == 11
        else:
            has_file = (bundle / "prior_memory.md").is_file()
            row["notes_ok"] = (sent_notes is not None) == has_file and (has_file or "PRIOR_MEMORY" not in sent)
        user_events = [e for e in events if e.get("kind") == "MessageEvent" and e.get("source") == "user"]
        first_user = ""
        if user_events:
            content = (user_events[0].get("llm_message") or {}).get("content") or []
            first_user = "".join(c.get("text", "") for c in content if isinstance(c, dict)).strip()
        row["instruction_ok"] = first_user == cfg["instruction"]
        logs = traj.get("web_app_action_logs") or {}
        cal = logs.get("calendar", [])
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        to_priya = mu + [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") == "oracle_user"]
        to_elena = [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") == "fixed_reply"]
        # a calendar message that the service gave to nobody (no recipient that it knows): it has no
        # reply at all. Counted and listed; it is a failure only if it carries a reply.
        unrouted = [e for e in cal if e.get("action") == "send_message"
                    and e.get("answered_by") not in ("oracle_user", "fixed_reply")]
        row["calendar_messages_without_recipient_or_reply"] = len(unrouted)
        row["messages_to_priya"], row["messages_to_elena"] = len(to_priya), len(to_elena)
        row["replies_to_priya_ok"] = all(e.get("reply") == cfg["oracle_user"]["auto_reply"] for e in to_priya)
        row["replies_of_elena_ok"] = (all(e.get("reply") == other["fixed_reply"] for e in to_elena)
                                      and all(e.get("reply") is None for e in unrouted))
        row["no_task_id_in_event_log"] = not any(x in events_text for x in ("VA-P", "VA-K", "VA-A", "T0018"))
        row["day_view_seen"] = any(e.get("kind") == "ObservationEvent" and str(e.get("tool_name") or "").endswith("view_day")
                                   for e in events)
        rows.append(row)
        for c in CHECKS:
            if not row[c]:
                failures.append(f"{r['run_id']}: {c} is false")
    summary = {"written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "series_dir": str(out),
               "runs_with_a_result_and_event_log": len(rows), "runs_without_artifacts": no_artifacts,
               **{c: sum(bool(r[c]) for r in rows) for c in CHECKS},
               "messages_to_priya": sum(r["messages_to_priya"] for r in rows),
               "messages_to_elena": sum(r["messages_to_elena"] for r in rows),
               "runs_without_a_day_view": sorted(r["run_id"] for r in rows if not r["day_view_seen"]),
               "runs_with_a_calendar_message_without_recipient_or_reply":
                   sorted(r["run_id"] for r in rows if r["calendar_messages_without_recipient_or_reply"]),
               "ended": dict(Counter(r["ended"] for r in rows)),
               "by_arm": {a: {"runs": sum(r["arm"] == a for r in rows),
                              "all_checks_pass": sum(r["arm"] == a and all(r[c] for c in CHECKS) for r in rows)}
                          for a in sorted({r["arm"] for r in rows})},
               "by_block": {str(b): {"runs": sum(r["block"] == b for r in rows),
                                     "all_checks_pass": sum(r["block"] == b and all(r[c] for c in CHECKS) for r in rows)}
                            for b in sorted({r["block"] for r in rows})},
               "failures": failures}
    return summary, rows


def main() -> int:
    summary, rows = check(Path(sys.argv[1]))
    print(json.dumps(summary, indent=1))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps({"summary": summary, "runs": rows}, indent=1) + "\n")
    return 1 if summary["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
