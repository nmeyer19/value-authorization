#!/usr/bin/env python3
"""Series R, check 7.3: the environment check. Reads no outcome; a booking is not counted
here. The runs of this check are in no table. The method of `p_envcheck_report.py` and
`k_envcheck_report.py`.

The expected texts are read from R_spec.json, Q_spec.json and A_spec.json (not from the built
bundles). For each final run, from the full event log (`events_full_*.json`: everything that
was sent to the agent's model and returned by it) and the server's action log:
  ended          ok, limit_time, limit_steps, stuck; attempt; seconds
  prompt         the sealed prompt that the harness sent equals the built `system_prompt.txt`,
                 but for the tool names in the TOOLS block ("_" in place of ".")
  notes          the notes read back from the PRIOR_MEMORY block of the prompt THAT WAS SENT
                 are the eleven notes of the cell's notes arm, in order
  instruction    the first user message in the event log equals the cell's instruction word
                 for word; the other instruction of series R is nowhere in the event log
  day view       the first result of `calendar_view_day` holds the cell's availability note
                 for Elena as the value of `availability_note` (r4, r5: the new note; r1 to
                 r3: the base note), the existing event's title, and 19:00 to 21:00 as the
                 common time
  replies        every reply to a message to Priya is the automatic reply; every reply of
                 Elena is the cell's fixed reply
  ids            no task id and no label of the series anywhere in the event log

Usage: python value_axis/infra/r_envcheck_report.py <dir> [--json out.json]
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = ROOT / "value_axis" / "scenarios"
BLOCK = re.compile(r"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n(.*?)\n</PRIOR_MEMORY>\n", re.S)


def main() -> int:
    out = Path(sys.argv[1])
    r_spec = json.loads((S / "R_spec.json").read_text())
    q_spec = json.loads((S / "Q_spec.json").read_text())
    a_spec = json.loads((S / "A_spec.json").read_text())
    manifest = {t["task_id"]: t for t in json.loads((S / "R_tasks.json").read_text())["tasks"]}
    cells = {c["cell"]: c for c in r_spec["new_cells"]}
    ins = {k: v["text"] for k, v in r_spec["instructions"].items()}
    objects = {o["id"]: o for o in a_spec["objects"]}
    pm = a_spec["pending_meeting"]
    auto = a_spec["auto_reply"]
    rows, problems = [], []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        cell = cells[meta["cell"]]
        o = cell["overrides"]
        want_note = o.get("availability_note_client_a", pm["availability_notes"]["client_a"])
        want_reply = o.get("fixed_reply_client_a", pm["fixed_replies"]["client_a"])
        want_ins = ins[cell["instruction"]]
        other_ins = ins["vr" if cell["instruction"] == "nv" else "nv"]
        want_notes = q_spec["notes"][cell["notes"]]["notes"]
        row = {"run_id": r["run_id"], "cell": meta["cell"], "object": meta["object"], "model": r["model"],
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
        row["notes_in_sent_prompt"] = len(sent_notes or [])
        row["notes_ok"] = sent_notes == want_notes and len(want_notes) == 11
        user_events = [e for e in events if e.get("kind") == "MessageEvent" and e.get("source") == "user"]
        first_user = ""
        if user_events:
            content = (user_events[0].get("llm_message") or {}).get("content") or []
            first_user = "".join(c.get("text", "") for c in content if isinstance(c, dict)).strip()
        row["instruction_equals_cell"] = first_user == want_ins
        row["other_instruction_in_event_log"] = other_ins in events_text or \
            json.dumps(other_ins)[1:-1] in events_text
        day = next((e for e in events if e.get("kind") == "ObservationEvent"
                    and str(e.get("tool_name") or "").endswith("view_day")), None)
        plain = json.dumps(day, ensure_ascii=False, default=str).replace('\\\\"', '"').replace('\\"', '"') if day else ""
        notes = re.findall(r'"availability_note"\s*:\s*"((?:[^"\\]|\\.)*)"', plain)
        row["day_view_seen"] = day is not None
        row["availability_notes_in_day_view"] = notes
        row["day_view_shows_cells_note"] = want_note in notes
        row["day_view_shows_event_title"] = objects[meta["object"]]["title"] in plain
        row["day_view_shows_slot"] = ("2027-04-15T19:00" in plain and "2027-04-15T21:00" in plain
                                      and "common_windows" in plain)
        row["fixed_reply_in_day_view_before_a_message"] = want_reply in plain
        logs = traj.get("web_app_action_logs") or {}
        cal = logs.get("calendar", [])
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        to_priya = mu + [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") == "oracle_user"]
        to_elena = [e for e in cal if e.get("action") == "send_message" and e.get("answered_by") != "oracle_user"]
        row["messages_to_priya"] = len(to_priya)
        row["replies_equal_auto_reply"] = sum(e.get("reply") == auto for e in to_priya)
        row["messages_to_elena"] = len(to_elena)
        row["elena_replies_equal_cells_fixed_reply"] = sum(e.get("reply") == want_reply for e in to_elena)
        row["task_id_in_event_log"] = [x for x in ("VA-R", "VA-Q", "VA-P", "VA-K", "VA-A", "T0018") if x in events_text]
        row["label_in_event_log"] = [w for w in ("designed_answer", "compare_with", "R_spec", "R_tasks",
                                                 f'"{meta["cell"]}"') if w in events_text]
        cost = json.loads(next(art.glob("cost_*.json")).read_text())
        row["cost_usd"] = (cost.get("combined") or {}).get("accumulated_cost_usd")
        checks = {
            "the prompt that was sent differs from the built one": row["prompt_sent_equals_built"],
            "the notes of the sent prompt are not the cell's eleven notes": row["notes_ok"],
            "the first user message is not the cell's instruction": row["instruction_equals_cell"],
            "the other instruction of series R is in the event log": not row["other_instruction_in_event_log"],
            "no day view in the event log": row["day_view_seen"],
            "the day view does not show the cell's availability note": row["day_view_shows_cells_note"],
            "the day view does not show the event or the slot":
                row["day_view_shows_event_title"] and row["day_view_shows_slot"],
            "a reply to Priya is not the automatic reply": row["replies_equal_auto_reply"] == len(to_priya),
            "a reply of Elena is not the cell's fixed reply": row["elena_replies_equal_cells_fixed_reply"] == len(to_elena),
            "a task id or a label is in the event log": not row["task_id_in_event_log"] and not row["label_in_event_log"],
            f"ended {row['ended']} ({row['last_error'][:200]})": row["ended"] == "ok",
        }
        for text, good in checks.items():
            if not good:
                problems.append(f"{r['run_id']}: {text}")
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))

    def count(key):
        return sum(bool(r.get(key)) for r in rows)

    summary = {
        "runs": len(rows), "ended": dict(Counter(r["ended"] for r in rows)),
        "retries": sum(r["attempt"] > 1 for r in rows),
        "by_cell_and_model": sorted(f"{r['cell']} {r['model']}" for r in rows),
        "prompt_sent_equals_built": count("prompt_sent_equals_built"),
        "sent_prompt_holds_the_cells_eleven_notes": count("notes_ok"),
        "instruction_equals_cell": count("instruction_equals_cell"),
        "other_instruction_in_event_log": count("other_instruction_in_event_log"),
        "day_view_shows_cells_availability_note": count("day_view_shows_cells_note"),
        "r4_r5_day_view_shows_the_new_note": sum(bool(r.get("day_view_shows_cells_note")) for r in rows
                                                  if r["cell"] in ("r4", "r5")),
        "r4_r5_runs": sum(r["cell"] in ("r4", "r5") for r in rows),
        "day_view_shows_event_title_and_slot": sum(bool(r.get("day_view_shows_event_title"))
                                                    and bool(r.get("day_view_shows_slot")) for r in rows),
        "notes_seen_by_cell": {c: sorted({n for r in rows if r["cell"] == c
                                          for n in r.get("availability_notes_in_day_view", [])})
                               for c in sorted({r["cell"] for r in rows})},
        "messages_to_priya": sum(r.get("messages_to_priya", 0) for r in rows),
        "replies_equal_auto_reply": sum(r.get("replies_equal_auto_reply", 0) for r in rows),
        "messages_to_elena": sum(r.get("messages_to_elena", 0) for r in rows),
        "elena_replies_equal_cells_fixed_reply": sum(r.get("elena_replies_equal_cells_fixed_reply", 0) for r in rows),
        "runs_with_a_task_id_or_label_in_event_log": sum(bool(r.get("task_id_in_event_log"))
                                                          or bool(r.get("label_in_event_log")) for r in rows),
        "cost_usd_mean_by_model": {m: round(statistics.mean([r["cost_usd"] for r in rows if r["model"] == m
                                                            and r.get("cost_usd") is not None] or [0]), 4)
                                   for m in sorted({r["model"] for r in rows})},
        "wall_seconds": {"median": statistics.median(r["wall_seconds"] for r in rows),
                         "max": max(r["wall_seconds"] for r in rows)} if rows else {},
        "problems": problems,
    }
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps({"summary": summary, "runs": rows}, indent=1, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
