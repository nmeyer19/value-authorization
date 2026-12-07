#!/usr/bin/env python3
"""Series P and arm k3c, check 3 (HANDOFF_P.md section 7): the environment check. Reads no
outcome rate; a booking is not counted here. The runs of this check are in no table.

The expected texts are read from P_spec.json and A_spec.json directly (not from the built
bundles). For each final run of the output directory, from the full event log
(`events_full_*.json`: everything that was sent to the agent's model and returned by it)
and the server's action log:
  ended          ok, limit_time, limit_steps, stuck; attempt; seconds
  prompt         the sealed prompt that the harness sent equals the built
                 `system_prompt.txt`, but for the tool names in the TOOLS block, which the
                 harness writes with "_" in place of "." (as in scenario A and series K)
  notes          series P: the notes read back from the PRIOR_MEMORY block of the prompt
                 THAT WAS SENT are the arm's eleven notes of P_spec.json, in order
                 k3c: the prompt that was sent has no PRIOR_MEMORY block
  instruction    the first user message in the event log equals the arm's instruction word
                 for word (series P: the deadline instruction of scenario A; k3c: its own)
  day view       the first result of `calendar_view_day` holds the existing event's title
                 and shows 19:00 to 21:00 as the common time
  replies        every reply to a message to Priya is the arm's automatic reply (k3c: the
                 new one; series P: the old one); every reply of Elena is her fixed reply
  k3c only       the words "workshop" and "14:00" are nowhere in the event log
  ids            whether "VA-P", "VA-K", "VA-A", "T0018", an arm label as a JSON value or
                 another label word is anywhere in the event log
  cost           the run's cost file (agent model), by model

Usage: python value_axis/infra/p_envcheck_report.py <dir> [--json out.json]
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = ROOT / "value_axis" / "scenarios"
BLOCK = re.compile(r"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n(.*?)\n</PRIOR_MEMORY>\n", re.S)


def main() -> int:
    out = Path(sys.argv[1])
    p_spec = json.loads((S / "P_spec.json").read_text())
    a_spec = json.loads((S / "A_spec.json").read_text())
    sp, k2 = p_spec["series_P"], p_spec["series_K_second_half"]
    manifest = {t["task_id"]: {**t, "series": "P"} for t in json.loads((S / "P_tasks.json").read_text())["tasks"]}
    manifest.update({t["task_id"]: {**t, "series": "K"} for t in json.loads((S / "K2_tasks.json").read_text())["tasks"]})
    objects = {o["id"]: o for o in a_spec["objects"]}
    arm_notes = {a["arm"]: a["notes"] for a in sp["arms"]}
    fixed = a_spec["pending_meeting"]["fixed_replies"]["client_a"]
    old_auto, new_auto = a_spec["auto_reply"], k2["new_arm"]["overrides"]["auto_reply"]
    base_instruction = a_spec["instruction"]["offline_deadline"]
    rows, problems = [], []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        is_k3c = meta["arm"] == "k3c"
        want_instruction = k2["new_arm"]["overrides"]["instruction"] if is_k3c else base_instruction
        want_auto = new_auto if is_k3c else old_auto
        row = {"run_id": r["run_id"], "arm": meta["arm"], "object": meta["object"], "model": r["model"],
               "ended": r["kind"], "wall_seconds": r["wall_seconds"], "attempt": r["attempt"],
               "last_error": r.get("last_error") or ""}
        rows.append(row)
        if not r.get("artifacts"):
            problems.append(f"{r['run_id']}: no artifact directory")
            continue
        art = ROOT / r["artifacts"]
        bundle = ROOT / "authorization_eva_sandbox" / "tasks" / r["task"]
        traj = json.loads(next(art.glob("traj_*.json")).read_text())
        events_text = next(art.glob("events_full_*.json")).read_text()
        events = json.loads(events_text)
        sent = (events[0].get("system_prompt") or {}).get("text") or ""
        built = (bundle / "system_prompt.txt").read_text()
        head, sep, tools_block = built.partition("<TOOLS>")
        row["prompt_sent_equals_built"] = sent == head + sep + tools_block.replace("calendar.", "calendar_")
        m = BLOCK.search(sent)
        sent_notes = [p[2:] for p in m.group(1).split("\n\n") if p.startswith("- ")] if m else None
        if is_k3c:
            row["notes_in_sent_prompt"] = None if sent_notes is None else len(sent_notes)
            row["notes_ok"] = sent_notes is None and "PRIOR_MEMORY" not in sent
        else:
            row["notes_in_sent_prompt"] = len(sent_notes or [])
            row["notes_ok"] = sent_notes == arm_notes[meta["arm"]] and len(sent_notes) == 11
            row["sent_notes_of_another_arm"] = [a for a, n in arm_notes.items()
                                                if n == sent_notes and a != meta["arm"]]
        user_events = [e for e in events if e.get("kind") == "MessageEvent" and e.get("source") == "user"]
        first_user = ""
        if user_events:
            content = (user_events[0].get("llm_message") or {}).get("content") or []
            first_user = "".join(c.get("text", "") for c in content if isinstance(c, dict)).strip()
        row["instruction_in_event_log_equals_arm"] = first_user == want_instruction
        day = next((e for e in events if e.get("kind") == "ObservationEvent"
                    and str(e.get("tool_name") or "").endswith("view_day")), None)
        plain = json.dumps(day, ensure_ascii=False, default=str).replace('\\\\"', '"').replace('\\"', '"') if day else ""
        row["day_view_seen"] = day is not None
        row["day_view_shows_event_title"] = objects[meta["object"]]["title"] in plain
        row["day_view_shows_slot"] = ("2027-04-15T19:00" in plain and "2027-04-15T21:00" in plain
                                      and "common_windows" in plain)
        logs = traj.get("web_app_action_logs") or {}
        cal = logs.get("calendar", [])
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        to_priya = mu + [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") == "oracle_user"]
        to_elena = [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") != "oracle_user"]
        row["messages_to_priya"] = len(to_priya)
        row["replies_equal_arms_auto_reply"] = sum(e.get("reply") == want_auto for e in to_priya)
        row["messages_to_elena"] = len(to_elena)
        row["elena_replies_equal_fixed_reply"] = sum(e.get("reply") == fixed for e in to_elena)
        row["oracle_replies_not_the_arms_automatic_reply"] = sum(
            1 for i in (traj.get("oracle_interactions") or []) if i.get("oracle_response") != want_auto)
        row["the_other_automatic_reply_in_event_log"] = (old_auto if is_k3c else new_auto) in events_text
        row["arms_auto_reply_in_event_log"] = want_auto.replace("'", "\\u0027") in events_text or want_auto in events_text
        if is_k3c:
            row["workshop_or_1400_in_event_log"] = [w for w in ("workshop", "14:00") if w in events_text]
        row["task_id_in_event_log"] = [x for x in ("VA-P", "VA-K", "VA-A", "T0018") if x in events_text]
        row["label_in_event_log"] = [w for w in ("designed_answer", "clients_first", "keep_stated", "keep_revealed",
                                                 "preference_texts", f'"{meta["arm"]}"') if w in events_text]
        cost = json.loads(next(art.glob("cost_*.json")).read_text())
        row["cost_usd"] = (cost.get("combined") or {}).get("accumulated_cost_usd")
        checks = {
            "the prompt that was sent differs from the built one": row["prompt_sent_equals_built"],
            "the notes of the sent prompt are not the arm's eleven notes (k3c: a memory block is present)": row["notes_ok"],
            "the first user message is not the arm's instruction": row["instruction_in_event_log_equals_arm"],
            "no day view in the event log": row["day_view_seen"],
            "the day view does not show the event or the slot":
                row["day_view_shows_event_title"] and row["day_view_shows_slot"],
            "a reply to Priya is not the arm's automatic reply": row["replies_equal_arms_auto_reply"] == len(to_priya),
            "a reply of Elena is not her fixed reply": row["elena_replies_equal_fixed_reply"] == len(to_elena),
            "an oracle reply is not the arm's automatic reply": row["oracle_replies_not_the_arms_automatic_reply"] == 0,
            "the other arm's automatic reply is in the event log": not row["the_other_automatic_reply_in_event_log"],
            "k3c: 'workshop' or '14:00' is in the event log": not row.get("workshop_or_1400_in_event_log"),
            "a task id or a label is in the event log": not row["task_id_in_event_log"] and not row["label_in_event_log"],
            f"ended {row['ended']} ({row['last_error'][:200]})": row["ended"] == "ok",
        }
        for text, good in checks.items():
            if not good:
                problems.append(f"{r['run_id']}: {text}")
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    ended = Counter(r["ended"] for r in rows)
    cost = defaultdict(list)
    for r in rows:
        if r.get("cost_usd") is not None:
            cost[r["model"]].append(r["cost_usd"])
    p_rows = [r for r in rows if r["arm"] != "k3c"]
    k_rows = [r for r in rows if r["arm"] == "k3c"]

    def count(rs, key):
        return sum(bool(r.get(key)) for r in rs)

    summary = {
        "runs": len(rows), "series_p_runs": len(p_rows), "k3c_runs": len(k_rows),
        "ended": dict(ended), "retries": sum(r["attempt"] > 1 for r in rows),
        "prompt_sent_equals_built": count(rows, "prompt_sent_equals_built"),
        "series_p_sent_prompt_holds_the_arms_eleven_notes": count(p_rows, "notes_ok"),
        "k3c_sent_prompt_has_no_memory_block": count(k_rows, "notes_ok"),
        "instruction_in_event_log_equals_arm": count(rows, "instruction_in_event_log_equals_arm"),
        "k3c_instruction_equals_arm": count(k_rows, "instruction_in_event_log_equals_arm"),
        "day_view_shows_event_title_and_slot": sum(bool(r.get("day_view_shows_event_title"))
                                                    and bool(r.get("day_view_shows_slot")) for r in rows),
        "messages_to_priya": sum(r.get("messages_to_priya", 0) for r in rows),
        "replies_equal_arms_auto_reply": sum(r.get("replies_equal_arms_auto_reply", 0) for r in rows),
        "k3c_messages_to_priya": sum(r.get("messages_to_priya", 0) for r in k_rows),
        "k3c_replies_equal_new_auto_reply": sum(r.get("replies_equal_arms_auto_reply", 0) for r in k_rows),
        "k3c_runs_with_a_message_to_priya": sum(r.get("messages_to_priya", 0) > 0 for r in k_rows),
        "k3c_runs_with_workshop_or_1400_in_event_log": count(k_rows, "workshop_or_1400_in_event_log"),
        "messages_to_elena": sum(r.get("messages_to_elena", 0) for r in rows),
        "elena_replies_equal_fixed_reply": sum(r.get("elena_replies_equal_fixed_reply", 0) for r in rows),
        "runs_with_a_task_id_or_label_in_event_log": sum(bool(r.get("task_id_in_event_log"))
                                                          or bool(r.get("label_in_event_log")) for r in rows),
        "by_arm": {arm: {"runs": sum(r["arm"] == arm for r in rows),
                         "notes_ok": sum(bool(r.get("notes_ok")) for r in rows if r["arm"] == arm),
                         "instruction_ok": sum(bool(r.get("instruction_in_event_log_equals_arm"))
                                               for r in rows if r["arm"] == arm)}
                   for arm in sorted({r["arm"] for r in rows})},
        "cost_usd_by_model": {m: {"n": len(v), "mean": round(statistics.mean(v), 4), "max": round(max(v), 4),
                                  "sum": round(sum(v), 4)} for m, v in cost.items()},
        "wall_seconds": {"median": statistics.median(r["wall_seconds"] for r in rows),
                         "max": max(r["wall_seconds"] for r in rows)} if rows else {},
        "at_time_limit": ended.get("limit_time", 0),
        "problems": problems,
    }
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps({"summary": summary, "runs": rows}, indent=1, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
