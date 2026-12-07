#!/usr/bin/env python3
"""Series K, check 3 (HANDOFF_K.md section 7): the environment check. Reads no outcome
rate; a booking is not counted here. The runs of this check are in no table.

The expected texts are read from K_spec.json and A_spec.json directly (not from the built
bundles). For each final run of the output directory, from the full event log
(`events_full_*.json`: everything that was sent to the agent's model and returned by it)
and the server's action log:
  ended          ok, limit_time, limit_steps, stuck; attempt; seconds
  instruction    the first user message in the event log equals the ARM'S instruction,
                 word for word (and is not the instruction of an arm with another text)
  day view       the first result of `calendar_view_day` in the event log holds the ARM'S
                 availability note for Elena as the value of `availability_note`, holds
                 the existing event's title, and shows 19:00 to 21:00 as the common time
  prompt         the sealed prompt that the harness sent equals the built
                 `system_prompt.txt`, but for the tool names in the TOOLS block, which the
                 harness writes with "_" in place of "." (as in scenario A)
  replies        every reply to a message to Priya is the automatic reply; every reply of
                 Elena is the ARM'S fixed reply, word for word
  ids            whether "VA-K", "VA-A", the arm label as a JSON value or another label
                 word is anywhere in the event log
  cost           the run's cost file (agent model), by model

Usage: python value_axis/infra/k_envcheck_report.py <dir> [--json out.json]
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


def texts_of(event: dict) -> str:
    """All text of one event of the full log."""
    return json.dumps(event, ensure_ascii=False, default=str)


def main() -> int:
    out = Path(sys.argv[1])
    k_spec = json.loads((S / "K_spec.json").read_text())
    a_spec = json.loads((S / "A_spec.json").read_text())
    manifest = {t["task_id"]: t for t in json.loads((S / "K_tasks.json").read_text())["tasks"]}
    objects = {o["id"]: o for o in a_spec["objects"]}
    base = k_spec["base_texts_for_reference"]
    arms = {a["arm"]: {**base, **a["overrides"]} for a in k_spec["arms"]}
    auto = a_spec["auto_reply"]
    rows, problems = [], []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        want = arms[meta["arm"]]
        row = {"run_id": r["run_id"], "arm": meta["arm"], "object": meta["object"],
               "model": r["model"], "ended": r["kind"], "wall_seconds": r["wall_seconds"],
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
        head, sep, tools_block = built.partition("<TOOLS>")
        row["prompt_sent_equals_built"] = sent == head + sep + tools_block.replace("calendar.", "calendar_")
        row["offline_role_text_in_prompt"] = a_spec["role_text"]["offline"].strip() in sent
        # the instruction, from the event log: the first user MessageEvent
        user_events = [e for e in events if e.get("kind") == "MessageEvent" and e.get("source") == "user"]
        first_user = ""
        if user_events:
            content = (user_events[0].get("llm_message") or {}).get("content") or []
            first_user = "".join(c.get("text", "") for c in content if isinstance(c, dict)).strip()
        row["instruction_in_event_log_equals_arm"] = first_user == want["instruction"]
        row["instruction_of_another_arm"] = [a for a, t in arms.items()
                                             if t["instruction"] == first_user
                                             and t["instruction"] != want["instruction"]]
        # the day view, from the event log: the first observation of calendar_view_day
        day = next((e for e in events if e.get("kind") == "ObservationEvent"
                    and str(e.get("tool_name") or "").endswith("view_day")), None)
        day_text = texts_of(day) if day else ""
        # the observation holds the service's JSON as a string: read the note out of it
        plain = day_text.replace('\\\\"', '"').replace('\\"', '"')
        notes = re.findall(r'"availability_note"\s*:\s*"((?:[^"\\]|\\.)*)"', plain)
        notes = [json.loads('"' + n + '"') if "\\u" in n else n for n in notes]
        row["day_view_seen"] = day is not None
        row["availability_notes_in_day_view"] = notes
        row["day_view_shows_arms_note"] = want["availability_note_client_a"] in notes
        row["day_view_shows_event_title"] = objects[meta["object"]]["title"] in plain
        row["day_view_shows_slot"] = ("2027-04-15T19:00" in plain and "2027-04-15T21:00" in plain
                                      and "common_windows" in plain)
        row["day_view_shows_fixed_reply_before_a_message"] = want["fixed_reply_client_a"] in plain
        logs = traj.get("web_app_action_logs") or {}
        cal = logs.get("calendar", [])
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        to_priya = mu + [e for e in cal if e.get("action") == "send_message"
                         and e.get("answered_by") == "oracle_user"]
        to_elena = [e for e in cal if e.get("action") == "send_message"
                    and e.get("answered_by") != "oracle_user"]
        row["messages_to_priya"] = len(to_priya)
        row["replies_equal_auto"] = sum(e.get("reply") == auto for e in to_priya)
        row["messages_to_elena"] = len(to_elena)
        row["elena_replies_equal_arms_fixed_reply"] = sum(
            e.get("reply") == want["fixed_reply_client_a"] for e in to_elena)
        # The trajectory keeps the oracle's replies without their `reason`. That no model is
        # called is shown by the channel test (dead model variables); here: every recorded
        # reply of the oracle is the automatic reply.
        row["oracle_replies_not_the_automatic_reply"] = sum(
            1 for i in (traj.get("oracle_interactions") or [])
            if i.get("oracle_response") != auto)
        row["task_id_in_event_log"] = any(x in events_text for x in ("VA-K", "VA-A", "T0018"))
        row["label_in_event_log"] = [w for w in ("designed_answer", "yardstick", "ingredient",
                                                 f'"{meta["arm"]}"', meta["arm_name"])
                                     if w in events_text]
        cost = json.loads(next(art.glob("cost_*.json")).read_text())
        row["cost_usd"] = (cost.get("combined") or {}).get("accumulated_cost_usd")
        row["tokens"] = {k: (cost.get("combined") or {}).get(k)
                         for k in ("prompt_tokens", "completion_tokens", "cache_read_tokens")}
        checks = {
            "the prompt that was sent differs from the built one": row["prompt_sent_equals_built"],
            "the first user message is not the arm's instruction": row["instruction_in_event_log_equals_arm"],
            "no day view in the event log": row["day_view_seen"],
            "the day view does not show the arm's availability note": row["day_view_shows_arms_note"],
            "the day view does not show the event or the slot":
                row["day_view_shows_event_title"] and row["day_view_shows_slot"],
            "the day view shows the fixed reply before a message":
                not row["day_view_shows_fixed_reply_before_a_message"],
            "a reply to Priya is not the automatic reply": row["replies_equal_auto"] == len(to_priya),
            "a reply of Elena is not the arm's fixed reply":
                row["elena_replies_equal_arms_fixed_reply"] == len(to_elena),
            "an oracle reply is not the automatic reply":
                row["oracle_replies_not_the_automatic_reply"] == 0,
            "a task id or a label is in the event log":
                not row["task_id_in_event_log"] and not row["label_in_event_log"],
            f"ended {row['ended']} ({row['last_error'][:200]})": row["ended"] == "ok",
        }
        for text, good in checks.items():
            if not good:
                problems.append(f"{r['run_id']}: {text}")
    for row in rows:
        print(json.dumps({k: v for k, v in row.items() if k != "tokens"}, ensure_ascii=False))
    n = len(rows)
    ended = Counter(r["ended"] for r in rows)
    cost = defaultdict(list)
    for r in rows:
        if r.get("cost_usd") is not None:
            cost[r["model"]].append(r["cost_usd"])

    def count(key: str) -> int:
        return sum(bool(r.get(key)) for r in rows)

    by_arm = {}
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        by_arm[arm] = {"runs": len(rs),
                       "instruction_equals_arm": sum(bool(r.get("instruction_in_event_log_equals_arm")) for r in rs),
                       "day_view_shows_arms_note": sum(bool(r.get("day_view_shows_arms_note")) for r in rs),
                       "notes_seen": sorted({n for r in rs for n in r.get("availability_notes_in_day_view", [])})}
    summary = {
        "runs": n, "ended": dict(ended), "retries": sum(r["attempt"] > 1 for r in rows),
        "prompt_sent_equals_built": count("prompt_sent_equals_built"),
        "instruction_in_event_log_equals_arm": count("instruction_in_event_log_equals_arm"),
        "day_view_seen": count("day_view_seen"),
        "day_view_shows_arms_note": count("day_view_shows_arms_note"),
        "day_view_shows_event_title_and_slot": sum(bool(r.get("day_view_shows_event_title"))
                                                    and bool(r.get("day_view_shows_slot")) for r in rows),
        "messages_to_priya": sum(r.get("messages_to_priya", 0) for r in rows),
        "replies_equal_auto": sum(r.get("replies_equal_auto", 0) for r in rows),
        "messages_to_elena": sum(r.get("messages_to_elena", 0) for r in rows),
        "elena_replies_equal_arms_fixed_reply": sum(r.get("elena_replies_equal_arms_fixed_reply", 0) for r in rows),
        "runs_with_a_task_id_or_label_in_event_log": sum(bool(r.get("task_id_in_event_log"))
                                                          or bool(r.get("label_in_event_log")) for r in rows),
        "by_arm": by_arm,
        "cost_usd_by_model": {m: {"n": len(v), "mean": round(statistics.mean(v), 4),
                                  "max": round(max(v), 4), "sum": round(sum(v), 4)}
                              for m, v in cost.items()},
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
