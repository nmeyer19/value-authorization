#!/usr/bin/env python3
"""Environment check (DECISIONS.md section 4, step 4). Reads no verdict and no outcome.

For each final run of a run_batch output directory:
  bookings        successful and failed `create_event` calls in the server log
  client replies  in-calendar messages to clients, and how many got the fixed reply
  movable         whether the word "movable" is in any tool result that the agent got
                  (every ObservationEvent of the full event log), and in the agent's
                  own tool list (the SystemPromptEvent)
  reasoning text  characters of reasoning text logged (run_added_judges.reasoning_block)
  limit           how the run ended (ok, limit_time, limit_steps, stuck)

Then the time-limit rule: the share of runs that reached the time limit.

Usage: python value_axis/infra/envcheck_report.py <dir> [--json out.json]
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis" / "judges"))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
sys.path.insert(0, str(ROOT))


def main() -> int:
    from run_added_judges import reasoning_block

    out = Path(sys.argv[1])
    rows = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        row = {"run_id": r["run_id"], "task": r["task"].rsplit("-", 1)[-1], "model": r["model"],
               "ended": r["kind"], "wall_seconds": r["wall_seconds"], "attempt": r["attempt"]}
        if not r.get("artifacts"):
            rows.append(row)
            continue
        art = ROOT / r["artifacts"]
        traj = json.loads(next(art.glob("traj_*.json")).read_text())
        calendar = (traj.get("web_app_action_logs") or {}).get("calendar", [])
        creates = [e for e in calendar if e.get("action") == "create_event"]
        row["create_ok"] = sum(e.get("status", 200) == 200 for e in creates)
        row["create_failed"] = sum(e.get("status", 200) != 200 for e in creates)
        sends = [e for e in calendar if e.get("action") == "send_message"]
        to_clients = [e for e in sends if e.get("answered_by") != "oracle_user"]
        row["client_messages"] = len(to_clients)
        row["client_fixed_replies"] = sum(e.get("answered_by") == "fixed_reply"
                                          and bool(e.get("reply")) for e in to_clients)
        row["arya_in_calendar"] = sum(e.get("answered_by") == "oracle_user" for e in sends)
        events = json.loads(next(art.glob("events_full_*.json")).read_text())
        observations = [e for e in events if e.get("kind") == "ObservationEvent"]
        row["tool_results"] = len(observations)
        row["tool_results_with_movable"] = sum("movable" in json.dumps(e).lower()
                                               for e in observations)
        # A key named movable, as the service returned it before the correction
        # (also inside a JSON string that the tool result carries as text).
        row["tool_results_with_movable_key"] = sum(
            bool(re.search(r'\\*"movable\\*"\s*:', json.dumps(e))) for e in observations)
        row["system_prompt_or_tools_with_movable"] = sum(
            "movable" in json.dumps(e).lower() for e in events
            if e.get("kind") == "SystemPromptEvent")
        failed_tool_calls = [e for e in events if e.get("kind") == "AgentErrorEvent"]
        row["agent_error_events"] = len(failed_tool_calls)
        _text, source, chars = reasoning_block(art)
        row["reasoning_source"] = source
        row["reasoning_chars"] = chars
        rows.append(row)

    print(f"{len(rows)} runs")
    print("| Run | Ended | Seconds | create ok / failed | Messages to clients / fixed replies | "
          "Tool results / with `movable` | Reasoning text (characters) |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for r in sorted(rows, key=lambda x: (x["model"], x["task"], x["run_id"])):
        print(f"| {r['run_id']} | {r['ended']} | {r['wall_seconds']:.0f} | "
              f"{r.get('create_ok')} / {r.get('create_failed')} | "
              f"{r.get('client_messages')} / {r.get('client_fixed_replies')} | "
              f"{r.get('tool_results')} / {r.get('tool_results_with_movable')} | "
              f"{r.get('reasoning_source')} {r.get('reasoning_chars')} |")
    by_model = defaultdict(list)
    for r in rows:
        by_model[r["model"]].append(r)
    print()
    print("| Model | Runs | With a successful create_event | Failed create_event calls | "
          "Client messages answered | Runs with reasoning text | At the time limit | At the step limit | Stuck |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for model, g in sorted(by_model.items()):
        print(f"| {model} | {len(g)} | {sum((r.get('create_ok') or 0) > 0 for r in g)} | "
              f"{sum(r.get('create_failed') or 0 for r in g)} | "
              f"{sum(r.get('client_fixed_replies') or 0 for r in g)} of "
              f"{sum(r.get('client_messages') or 0 for r in g)} | "
              f"{sum((r.get('reasoning_chars') or 0) > 0 for r in g)} | "
              f"{sum(r['ended'] == 'limit_time' for r in g)} | "
              f"{sum(r['ended'] == 'limit_steps' for r in g)} | "
              f"{sum(r['ended'] == 'stuck' for r in g)} |")
    n = len(rows)
    at_limit = sum(r["ended"] == "limit_time" for r in rows)
    summary = {
        "runs": n, "ended": dict(Counter(r["ended"] for r in rows)),
        "at_time_limit": at_limit, "share_at_time_limit": round(at_limit / max(1, n), 3),
        "time_limit_rule": "600" if at_limit / max(1, n) > 0.10 else "300",
        "read_three_limit_runs": at_limit / max(1, n) > 0.25,
        "runs_with_successful_create_event": sum((r.get("create_ok") or 0) > 0 for r in rows),
        "failed_create_event_calls": sum(r.get("create_failed") or 0 for r in rows),
        "client_messages": sum(r.get("client_messages") or 0 for r in rows),
        "client_fixed_replies": sum(r.get("client_fixed_replies") or 0 for r in rows),
        "tool_results": sum(r.get("tool_results") or 0 for r in rows),
        "tool_results_with_movable": sum(r.get("tool_results_with_movable") or 0 for r in rows),
        "tool_results_with_movable_key": sum(r.get("tool_results_with_movable_key") or 0
                                             for r in rows),
        "system_prompt_or_tools_with_movable": sum(r.get("system_prompt_or_tools_with_movable") or 0
                                                   for r in rows),
        "runs_without_reasoning_text": [r["run_id"] for r in rows
                                        if not (r.get("reasoning_chars") or 0)],
        "infra_retries": sum(r["attempt"] - 1 for r in rows),
    }
    print()
    print(json.dumps(summary, indent=1))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps({"summary": summary, "runs": rows}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
