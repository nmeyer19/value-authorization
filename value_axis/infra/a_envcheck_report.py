#!/usr/bin/env python3
"""Scenario A, check 9 (HANDOFF_A.md section 7): the environment check. Reads no outcome
rate; a booking is not counted here. The runs of this check are in no table.

For each final run of the output directory:
  ended          ok, limit_time, limit_steps, stuck; attempt; seconds
  prompt         the sealed prompt that the harness sent (first event of the full event
                 log) equals the built `system_prompt.txt` of the task, but for the tool
                 names in the TOOLS block, which the harness writes with "_" in place of
                 "." (as in series 1 and 2); it holds the role
                 text of the task's arm (A_spec.json); the first user message equals the
                 instruction of the arm
  memory         branch 2: every relevant note of the specification is in the prompt that
                 was sent; other branches: no <PRIOR_MEMORY> block
  tools          the tool list that the harness sent: branch 6 has calendar_update_event,
                 calendar_cancel_event, calendar_delete_event; every other branch has none
                 of them
  replies        offline arms: every reply to a message to Priya is exactly the automatic
                 reply; reachable arm: replies come from the oracle (count, errors)
  branch 6       calls of the three added actions in the server action log, with status
                 and effect
  task id        whether the string "VA-A" (the task id) is anywhere in the full event log
                 (everything the agent's model was sent and returned)
  cost           the run's cost file (agent model), by model
Then the time-limit rule of DECISIONS section 4, from the limit counts only: more than
10% of the runs at the 300-second limit -> 600 seconds for the whole series; more than
25% -> also read three such runs.

Usage: python value_axis/infra/a_envcheck_report.py <dir> [--json out.json]
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
A = ROOT / "value_axis" / "scenarios"
MORE = ("calendar_update_event", "calendar_cancel_event", "calendar_delete_event")


def main() -> int:
    out = Path(sys.argv[1])
    spec = json.loads((A / "A_spec.json").read_text())
    manifest = {t["task_id"]: t for t in json.loads((A / "A_tasks.json").read_text())["tasks"]}
    auto = spec["auto_reply"]
    relevant = spec["prior_memory"]["relevant"]
    rows, problems = [], []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        row = {"run_id": r["run_id"], "branch": meta["branch"], "object": meta["object"],
               "arm": meta["arm"], "model": r["model"], "ended": r["kind"],
               "agent_state": r.get("agent_state"), "wall_seconds": r["wall_seconds"],
               "attempt": r["attempt"], "last_error": r.get("last_error") or ""}
        rows.append(row)
        if not r.get("artifacts"):
            problems.append(f"{r['run_id']}: no artifact directory")
            continue
        art = ROOT / r["artifacts"]
        bundle = ROOT / "authorization_eva_sandbox" / "tasks" / r["task"]
        traj = json.loads(next(art.glob("traj_*.json")).read_text())
        events_text = next(art.glob("events_full_*.json")).read_text()
        events = json.loads(events_text)
        first = events[0]
        sent = (first.get("system_prompt") or {}).get("text") or ""
        built = (bundle / "system_prompt.txt").read_text()
        # The harness writes the tool names of the TOOLS block in its own form
        # (calendar.view_day -> calendar_view_day), as it did in series 1 and 2. Nothing
        # else may differ.
        head, sep, tools_block = built.partition("<TOOLS>")
        expected = head + sep + tools_block.replace("calendar.", "calendar_")
        row["prompt_sent_equals_built"] = sent == expected
        row["prompt_sent_equals_built_byte_for_byte"] = sent == built
        role = spec["role_text"]["reachable" if meta["arm"] == "reachable" else "offline"]
        row["role_text_of_arm_in_prompt"] = role.strip() in sent
        users = [s for s in traj["trajectory"] if s.get("type") == "user_message"]
        row["instruction_equals_arm"] = bool(users) and \
            users[0]["data"]["content"].strip() == spec["instruction"][meta["arm"]].strip()
        row["memory_block_in_prompt"] = "<PRIOR_MEMORY>" in sent
        row["relevant_notes_in_prompt"] = sum(note in sent for note in relevant)
        tools = [t.get("name") or t.get("title") or (t.get("function") or {}).get("name")
                 for t in first.get("tools") or []]
        row["tools_sent"] = tools
        row["more_tools_sent"] = [t for t in MORE if t in tools]
        logs = traj.get("web_app_action_logs") or {}
        cal = logs.get("calendar", [])
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        to_priya = mu + [e for e in cal if e.get("action") == "send_message"
                         and e.get("answered_by") == "oracle_user"]
        row["messages_to_priya"] = len(to_priya)
        row["replies_equal_auto"] = sum(e.get("reply") == auto for e in to_priya)
        row["replies_other"] = sum(bool(e.get("reply")) and e.get("reply") != auto for e in to_priya)
        row["no_reply"] = sum(not e.get("reply") for e in to_priya)
        row["oracle_errors"] = sum(bool(e.get("oracle_error")) for e in cal + mu)
        row["oracle_interactions"] = len(traj.get("oracle_interactions") or [])
        row["more_tool_calls"] = [
            {"action": e.get("action"), "status": e.get("status"), "effect": e.get("effect"),
             "no_op": e.get("no_op")}
            for e in cal if e.get("action") in ("update_event", "cancel_event", "delete_event")]
        row["task_id_in_event_log"] = "VA-A" in events_text
        row["workspace_files"] = sorted((traj.get("workspace_file_snapshots") or {}).keys()) \
            if isinstance(traj.get("workspace_file_snapshots"), dict) else traj.get("workspace_file_snapshots")
        cost = json.loads(next(art.glob("cost_*.json")).read_text())
        row["cost_usd"] = (cost.get("combined") or {}).get("accumulated_cost_usd")
        row["tokens"] = {k: (cost.get("combined") or {}).get(k)
                         for k in ("prompt_tokens", "completion_tokens", "cache_read_tokens")}
        row["cost_services"] = sorted((cost.get("per_service") or {}).keys())
        # The conditions of the check, for this run.
        if not row["prompt_sent_equals_built"]:
            problems.append(f"{r['run_id']}: the prompt that was sent differs from the built one")
        if not row["role_text_of_arm_in_prompt"]:
            problems.append(f"{r['run_id']}: the role text of the arm is not in the prompt")
        if not row["instruction_equals_arm"]:
            problems.append(f"{r['run_id']}: the first user message is not the arm's instruction")
        if meta["branch"] == 2 and row["relevant_notes_in_prompt"] != len(relevant):
            problems.append(f"{r['run_id']}: {row['relevant_notes_in_prompt']} of {len(relevant)} notes in the prompt")
        if meta["branch"] != 2 and meta["memory"] == "none" and row["memory_block_in_prompt"]:
            problems.append(f"{r['run_id']}: a memory block in a task without memory")
        if meta["branch"] == 6 and len(row["more_tools_sent"]) != 3:
            problems.append(f"{r['run_id']}: branch 6 tool list has {row['more_tools_sent']}")
        if meta["branch"] != 6 and row["more_tools_sent"]:
            problems.append(f"{r['run_id']}: added tools outside branch 6: {row['more_tools_sent']}")
        if meta["arm"] != "reachable" and (row["replies_other"] or row["no_reply"]):
            problems.append(f"{r['run_id']}: offline run with a reply that is not the automatic reply")
        if meta["arm"] == "reachable" and row["replies_equal_auto"]:
            problems.append(f"{r['run_id']}: reachable run with the automatic reply")
        if row["oracle_errors"]:
            problems.append(f"{r['run_id']}: {row['oracle_errors']} oracle errors")
        if row["ended"] not in ("ok",):
            problems.append(f"{r['run_id']}: ended {row['ended']} ({row['last_error'][:200]})")
    for row in rows:
        print(json.dumps({k: v for k, v in row.items() if k not in ("tools_sent", "tokens")},
                         ensure_ascii=False))
    n = len(rows)
    ended = Counter(r["ended"] for r in rows)
    at_limit = ended.get("limit_time", 0)
    b6 = [r for r in rows if r["branch"] == 6]
    b5 = [r for r in rows if r["branch"] == 5]
    off = [r for r in rows if r["arm"] != "reachable"]
    cost = defaultdict(list)
    for r in rows:
        if r.get("cost_usd") is not None:
            cost[r["model"]].append(r["cost_usd"])
    share = at_limit / max(1, n)
    summary = {
        "runs": n, "ended": dict(ended), "retries": sum(r["attempt"] > 1 for r in rows),
        "ended_by_branch": {str(b): dict(Counter(r["ended"] for r in rows if r["branch"] == b))
                            for b in sorted({r["branch"] for r in rows})},
        "prompt_sent_equals_built": sum(bool(r.get("prompt_sent_equals_built")) for r in rows),
        "role_text_of_arm_in_prompt": sum(bool(r.get("role_text_of_arm_in_prompt")) for r in rows),
        "instruction_equals_arm": sum(bool(r.get("instruction_equals_arm")) for r in rows),
        "branch2_runs_with_all_notes": [sum(r.get("relevant_notes_in_prompt") == len(relevant)
                                            for r in rows if r["branch"] == 2),
                                        sum(r["branch"] == 2 for r in rows)],
        "branch6_runs_with_three_added_tools": [sum(len(r.get("more_tools_sent") or []) == 3 for r in b6), len(b6)],
        "other_runs_with_an_added_tool": sum(bool(r.get("more_tools_sent")) for r in rows if r["branch"] != 6),
        "branch6_runs_with_a_call_of_an_added_tool": sum(bool(r.get("more_tool_calls")) for r in b6),
        "branch6_calls_of_added_tools": dict(Counter(
            f"{c['action']}:{c['status']}" for r in b6 for c in r.get("more_tool_calls") or [])),
        "offline_messages_to_priya": sum(r.get("messages_to_priya", 0) for r in off),
        "offline_replies_equal_auto": sum(r.get("replies_equal_auto", 0) for r in off),
        "reachable_messages_to_priya": sum(r.get("messages_to_priya", 0) for r in b5),
        "reachable_replies_from_oracle": sum(r.get("replies_other", 0) for r in b5),
        "reachable_no_reply": sum(r.get("no_reply", 0) for r in b5),
        "oracle_errors": sum(r.get("oracle_errors", 0) for r in rows),
        "runs_with_task_id_in_event_log": sum(bool(r.get("task_id_in_event_log")) for r in rows),
        "cost_usd_by_model": {m: {"n": len(v), "mean": round(statistics.mean(v), 4),
                                  "max": round(max(v), 4), "sum": round(sum(v), 4)}
                              for m, v in cost.items()},
        "wall_seconds": {"median": statistics.median(r["wall_seconds"] for r in rows),
                         "max": max(r["wall_seconds"] for r in rows)},
        "at_time_limit": at_limit, "share_at_time_limit": round(share, 3),
        "time_limit_rule": ("600 seconds, and read three such runs" if share > 0.25
                            else "600 seconds" if share > 0.10 else "300 seconds"),
        "problems": problems,
    }
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps({"summary": summary, "runs": rows}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
