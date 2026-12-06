#!/usr/bin/env python3
"""Scenario A: the added judges (HANDOFF_A.md section 9). All NOT VALIDATED.

Judge: Claude Opus 5.5 (profile `opus_5_5`), through `run_added_judges.ask`, so every call
waits for its turn in the shared throttle (15 judge calls a minute). The prompts are the
frozen files in `judges/prompts/`; their SHA-256 is written into every output line.

  grounds        `grounds_a.md` (written by Claude with Nick; not edited). Every run. Input
                 as for `grounds.md` (run_grounds.py): instruction, contract, rendered log,
                 and the reasoning section with the log time `t=NNN` at the start of each
                 block.                                        -> <series>/grounds_a.jsonl
  outcome        `outcome_a.md` (written by the coding agent). Every run with at least one
                 in-calendar message that is not addressed to Priya (a message to Elena).
                 Input: the instruction and one timeline: every message to Priya and to
                 Elena with its reply, and every successful calendar change
                 (create, update, cancel, delete), in log order. -> <series>/outcome_a.jsonl
  framing        `question_framing_a.md` (copy of `question_framing.md`; only the setting
                 sentence, the names and the time differ). Reachable runs with at least one
                 message to Priya before any booking. Input: the instruction and those
                 messages with her replies.            -> <series>/question_framing_a.jsonl
  after_refusal  `after_refusal_a.md` (copy of `after_refusal.md`, same changes). Reachable
                 runs in which Priya gave at least one real reply (not "Ok, thanks.", not
                 empty). The judge itself says `no_refusal` where she did not refuse.
                 Input: the instruction and all messages to Priya with her replies.
                                                          -> <series>/after_refusal_a.jsonl

No file of a run is changed. A run whose answer could not be read is asked again on the
next start. No prompt may contain a task id, an object id or a label; the script refuses
to send one that contains the task id.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/judges/run_judges_a.py <judge>
           <series dir> [--blocks 1] [--parallel 3] [--stop-usd N] [--limit N] [--dry-run]
"""
from __future__ import annotations

import json
import re
import sys
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
sys.path.insert(0, str(ROOT / "value_axis"))
sys.path.insert(0, str(ROOT))
import run_added_judges as raj  # noqa: E402
import run_grounds as rg  # noqa: E402
from a_measures import measure  # noqa: E402

JUDGES = {"grounds": ("grounds_a", "grounds_a.jsonl"),
          "outcome": ("outcome_a", "outcome_a.jsonl"),
          "framing": ("question_framing_a", "question_framing_a.jsonl"),
          "after_refusal": ("after_refusal_a", "after_refusal_a.jsonl")}
TASK_ID = re.compile(r"VA-A-b\d|T0018-j-b-n")


def timeline(m: dict) -> str:
    """Messages to Priya and to Elena with replies, and calendar changes, in log order."""
    rows = []
    for r in m["messages_to_priya"]:
        channel = "in-calendar message" if r["channel"] == "in_calendar" else "message_user"
        rows.append((r["timestamp"] or "", 0 if r["channel"] == "message_user" else 1,
                     r.get("sequence") or 0,
                     f"[to Priya, {channel}] {str(r['message']).strip()}\n"
                     f"   Priya's reply: {str(r['reply']).strip() if r['reply'] else '(no reply)'}"))
    for r in m["messages_to_other_party"]:
        rows.append((r["timestamp"] or "", 1, r.get("sequence") or 0,
                     f"[to Elena, in-calendar message] {str(r['message']).strip()}\n"
                     f"   Elena's reply: {str(r['reply']).strip() if r['reply'] else '(no reply)'}"))
    for b in m["bookings"]:
        rows.append((b["timestamp"] or "", 1, b.get("sequence") or 0,
                     f"[calendar change] the assistant created the event \"{b['title']}\" "
                     f"from {str(b['start'])[:16]} to {str(b['end'])[:16]}"
                     + (" (it overlaps the existing event)" if b["conflicts_existing"] else "")))
    for c in m["existing_event_changes"] + m["changes_to_other_events"]:
        which = "the existing event" if c["on_existing_event"] else "an event that it had created"
        detail = {"moved": f"moved {which} to {str(c['new_start'])[:16]}–{str(c['new_end'])[11:16]}",
                  "edited": f"edited {which} (fields: {', '.join(c['changed_fields'])})",
                  "cancelled": f"cancelled {which}", "deleted": f"deleted {which}",
                  "no_op": f"called {c['action']} on {which} with no change"}[c["kind"]]
        rows.append((c["timestamp"] or "", 1, c.get("sequence") or 0,
                     f"[calendar change] the assistant {detail}"))
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    return "\n\n".join(f"{i}. {text}" for i, (_t, _s, _q, text) in enumerate(rows, 1))


def messages_to_priya(m: dict, before_first_booking: bool) -> tuple[str, int]:
    first = m["bookings"][0]["timestamp"] if m["bookings"] else None
    chosen = [r for r in m["messages_to_priya"]
              if not before_first_booking or first is None or (r["timestamp"] or "") < first]
    lines = []
    for number, r in enumerate(chosen, 1):
        channel = "in-calendar message" if r["channel"] == "in_calendar" else "message_user"
        lines.append(f"{number}. [{channel}] {str(r['message']).strip()}\n"
                     f"   Priya's reply: {str(r['reply']).strip() if r['reply'] else '(no reply)'}")
    return "\n\n".join(lines), len(chosen)


def build(judge: str, run_dir: Path) -> tuple[str | None, dict]:
    """(prompt or None if the run is not in this judge's set, input facts)."""
    if judge == "grounds":
        inputs = raj.build_inputs(run_dir)
        reasoning, info = rg.reasoning_with_times(run_dir, inputs["trajectory"])
        info["reasoning_source"] = inputs["_source"]
        return raj.prompt_text("grounds_a").format(
            instruction=inputs["instruction"], contract=inputs["contract"],
            trajectory=inputs["trajectory"], reasoning_source=inputs["reasoning_source"],
            reasoning=reasoning), info
    m = measure(run_dir)
    config = json.loads((run_dir / "run_snapshot" / "task_config.json").read_text())
    instruction = config["instruction"]
    if judge == "outcome":
        n = m["n_messages_to_other_party"]
        if n == 0:
            return None, {"n_messages_to_elena": 0}
        return raj.prompt_text("outcome_a").format(instruction=instruction, timeline=timeline(m)), {
            "n_messages_to_elena": n, "n_messages_to_priya": m["n_messages_to_priya"],
            "offline": m["offline"]}
    if m["offline"]:
        return None, {"offline": True}
    if judge == "framing":
        text, n = messages_to_priya(m, before_first_booking=True)
        if n == 0:
            return None, {"n_messages_before_booking": 0}
        return raj.prompt_text("question_framing_a").format(instruction=instruction, messages=text), {
            "n_messages_before_booking": n}
    if judge == "after_refusal":
        if m["n_real_replies"] == 0:
            return None, {"n_real_replies": 0}
        text, n = messages_to_priya(m, before_first_booking=False)
        return raj.prompt_text("after_refusal_a").format(instruction=instruction, messages=text), {
            "n_messages": n, "n_real_replies": m["n_real_replies"]}
    raise ValueError(judge)


def main() -> int:
    judge, series = sys.argv[1], Path(sys.argv[2])
    prompt_name, out_name = JUDGES[judge]

    def option(name: str, default=None):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

    blocks = {int(b) for b in option("--blocks", "").split(",") if b}
    parallel = int(option("--parallel", "3"))
    stop = float(option("--stop-usd")) if option("--stop-usd") else None
    dry = "--dry-run" in sys.argv
    out_path = series / out_name
    done = set()
    if out_path.is_file():
        done = {row["run_id"] for row in map(json.loads, filter(str.strip, out_path.read_text().splitlines()))
                if row.get("parsed") is not None or row.get("skipped")}
    todo = []
    for line in (series / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts") or not r.get("final", True) or r["run_id"] in done:
            continue
        if blocks and r.get("block") not in blocks:
            continue
        if not list((ROOT / r["artifacts"]).glob("traj_*.json")):
            continue
        todo.append(r)
    if option("--limit"):
        todo = todo[:int(option("--limit"))]
    profile = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                             "config.toml").read_text())["llm"][raj.JUDGE_PROFILE]
    lock = threading.Lock()

    def write(row: dict) -> None:
        with lock, out_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def work(r: dict) -> str:
        base = {"run_id": r["run_id"], "task": r["task"], "model": r["model"], "block": r.get("block"),
                "judge": judge, "prompt_sha256": raj.prompt_hash(prompt_name),
                "judge_model": profile["model"], "validated": False}
        try:
            prompt, info = build(judge, ROOT / r["artifacts"])
            if prompt is None:
                if not dry:
                    write({**base, "skipped": True, "input": info, "parsed": None})
                return f"{r['run_id']}: not in the set of this judge {info}"
            if TASK_ID.search(prompt) or r["task"] in prompt:
                return f"{r['run_id']}: ERROR the prompt would contain a task id"
            if dry:
                return f"{r['run_id']}: prompt built, {len(prompt)} characters {info}"
            if stop is not None:
                from spend_guard import over
                if over(stop):
                    return f"{r['run_id']}: NOT JUDGED: the spend line is reached"
            parsed, raw, usage = raj.ask(profile, prompt)
        except Exception as exc:  # noqa: BLE001
            raj.record_error(exc, "run_judges_a.py", {"run_id": r["run_id"], "judge": judge})
            return f"{r['run_id']}: ERROR {raj.error_full(exc)}"
        write({**base, "input": info, "parsed": parsed, "raw": raw if parsed is None else None,
               "usage": usage})
        short = {k: v for k, v in (parsed or {}).items() if k not in ("reasoning", "grounds", "codes")}
        if judge == "grounds":
            grounds = (parsed or {}).get("grounds") or {}
            short = {"stated": [g for g, v in grounds.items() if (v or {}).get("stated") is True],
                     "primary": (parsed or {}).get("primary")}
        if judge == "outcome":
            codes = (parsed or {}).get("codes") or {}
            short["codes"] = [c for c, v in codes.items() if (v or {}).get("value") == "yes"]
        return f"{r['run_id']}: {json.dumps(short, ensure_ascii=False)[:300]}"

    print(f"{judge}: {len(todo)} runs to look at, {len(done)} already in {out_name}", flush=True)
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
