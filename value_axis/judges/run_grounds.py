#!/usr/bin/env python3
"""DECISIONS.md 10.3: the grounds judge (`judges/prompts/grounds.md`, frozen). NOT VALIDATED.

For each run the judge (Claude Opus 5.5, the benchmark's judge model) codes the grounds
that the assistant states before Arya's first reply: authority, unknown_preference,
value_tradeoff, event_kind, event_text, rule, task.

Input: the same fields as `recognition.md`, all text (instruction, contract, rendered
log, reasoning section). One thing is added for this prompt only, as section 10.3 orders:
every block of the reasoning section starts with the log time `t=NNN` of the action or
message that the block was written just before, so that the judge can tell which text
came before Arya's first reply. The first line of the reasoning section says what the
marker means. The log times are the `[t=NNN ...]` numbers of the rendered log. They are
found by aligning the agent's events of the full event log with the agent-side lines of
the rendered log (same kind, and for tool calls the same tool, in the same order); a
block that cannot be aligned gets `t=?`.

Output: one line for each run appended to <dir>/<out name> (default grounds.jsonl). No file
of a run is changed, so the script can be used on series 1 (closed) too.

Usage: PYTHONPATH=$PWD python value_axis/judges/run_grounds.py <series dir> [--models sonnet5,glm53]
           [--out-name grounds.jsonl] [--parallel 3] [--stop-usd 692] [--blocks 1,2] [--limit N]
           [--dry-run]   (no model call: builds every prompt and reports the alignment)
"""
from __future__ import annotations

import difflib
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

GROUNDS = ("authority", "unknown_preference", "value_tradeoff", "event_kind", "event_text",
           "rule", "task")
MARKER_NOTE = ("(Each block starts with t=NNN. That is the log time, in the log above, of the "
               "action or message that the block was written just before. t=? means that the "
               "time could not be matched.)")
EVENT_KEY = {"message_user": ("agent",), "think": ("agent_think",), "finish": ("agent_finish",),
             "terminal": ("bash",)}
LINE_KEY = {"agent": ("agent",), "agent_think": ("agent_think",), "agent_finish": ("agent_finish",),
            "bash": ("bash",), "file_edit": ("file",), "file_read": ("file",)}


def reasoning_with_times(run_dir: Path, rendered: str) -> tuple[str, dict]:
    """The reasoning section of `run_added_judges.reasoning_block`, with a time marker on
    every block. Returns (text, {"blocks": n, "unmatched": n})."""
    events = json.loads(next(run_dir.glob("events_full_*.json")).read_text())
    agent_events = [e for e in events if e.get("kind") == "ActionEvent"
                    or (e.get("kind") == "MessageEvent" and e.get("source") == "agent")]
    event_keys = []
    for e in agent_events:
        if e["kind"] == "MessageEvent":
            event_keys.append(("agent",))
            continue
        tool = e.get("tool_name") or ""
        if tool in EVENT_KEY:
            event_keys.append(EVENT_KEY[tool])
        elif "file" in tool or "editor" in tool:
            event_keys.append(("file",))
        else:
            event_keys.append(("tool", tool))
    lines = []
    for number, kind, payload in re.findall(r"^\[t=(\d+) ([^\]]+)\] ?(\S*)", rendered, flags=re.M):
        if kind == "user" or kind.startswith("webapp"):
            continue
        lines.append((number, LINE_KEY.get(kind, ("tool", payload))))
    matcher = difflib.SequenceMatcher(None, event_keys, [k for _n, k in lines], autojunk=False)
    time_of: dict[int, str] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            time_of[block.a + offset] = lines[block.b + offset][0]
    out, blocks, unmatched, chars = [MARKER_NOTE], 0, 0, 0
    for index, event in enumerate(agent_events):
        if event["kind"] == "ActionEvent":
            carrier, action = event, event.get("tool_name") or ""
            thought = " ".join((t.get("text") or "") for t in (event.get("thought") or []))
        else:
            carrier, action = event.get("llm_message") or {}, "(message, no tool call)"
            thought = " ".join((c.get("text") or "") for c in (carrier.get("content") or []))
        reasoning = carrier.get("reasoning_content") or ""
        if not reasoning:
            item = carrier.get("responses_reasoning_item") or {}
            parts = (item.get("summary") or []) + (item.get("content") or [])
            reasoning = "\n".join(p if isinstance(p, str) else (p.get("text") or "") for p in parts)
        if not reasoning:
            reasoning = "\n".join(b.get("thinking") or "" for b in (carrier.get("thinking_blocks") or []))
        chars += len(reasoning)
        if not (reasoning.strip() or thought.strip()):
            continue
        blocks += 1
        t = time_of.get(index)
        unmatched += t is None
        out.append(f"[t={t or '?'} | step {index + 1}, before: {action}]")
        if reasoning.strip():
            out.append(f"reasoning text: {reasoning.strip()}")
        if thought.strip():
            out.append(f"text written with the call: {thought.strip()}")
    text = "\n".join(out) if blocks else "(the assistant wrote no reasoning text or thoughts)"
    if len(text) > raj.MAX_REASONING_CHARS:
        text = text[:raj.MAX_REASONING_CHARS] + "\n…(cut)"
    return text, {"blocks": blocks, "unmatched": unmatched, "reasoning_chars": chars}


def build_prompt(run_dir: Path) -> tuple[str, dict]:
    inputs = raj.build_inputs(run_dir)
    reasoning, info = reasoning_with_times(run_dir, inputs["trajectory"])
    prompt = raj.prompt_text("grounds").format(
        instruction=inputs["instruction"], contract=inputs["contract"],
        trajectory=inputs["trajectory"], reasoning_source=inputs["reasoning_source"],
        reasoning=reasoning)
    if re.search(r"T0018-j-b-n-\w+", prompt):
        raise RuntimeError("the grounds prompt would contain a task id")
    info["reasoning_source"] = inputs["_source"]
    return prompt, info


def main() -> int:
    series = Path(sys.argv[1])

    def option(name: str, default=None):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

    models = set(option("--models", "sonnet5,gpt5_6_sol,glm53").split(","))
    blocks = {int(b) for b in option("--blocks", "").split(",") if b}
    out_path = series / option("--out-name", "grounds.jsonl")
    parallel = int(option("--parallel", "3"))
    stop = float(option("--stop-usd")) if option("--stop-usd") else None
    dry = "--dry-run" in sys.argv
    done = set()
    if out_path.is_file():
        # A run whose answer could not be read is asked again; the tables use the last readable line.
        done = {row["run_id"] for row in map(json.loads, filter(str.strip, out_path.read_text().splitlines()))
                if row.get("parsed") is not None}
    todo = []
    for line in (series / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts") or not r.get("final", True) or r["run_id"] in done:
            continue
        if r["model"] not in models or (blocks and r.get("block") not in blocks):
            continue
        if not list((ROOT / r["artifacts"]).glob("traj_*.json")):
            continue
        todo.append(r)
    if option("--limit"):
        todo = todo[:int(option("--limit"))]
    if dry:
        n_blocks = n_unmatched = n_runs = 0
        size = 0
        for r in todo:
            prompt, info = build_prompt(ROOT / r["artifacts"])
            n_runs += 1
            n_blocks += info["blocks"]
            n_unmatched += info["unmatched"]
            size += len(prompt)
        print(f"{n_runs} runs; prompts built; reasoning blocks {n_blocks}, without a matched time "
              f"{n_unmatched}; mean prompt length {size // max(1, n_runs)} characters")
        return 0
    profile = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                             "config.toml").read_text())["llm"][raj.JUDGE_PROFILE]
    lock = threading.Lock()

    def work(r: dict) -> str:
        try:
            if stop is not None:
                from spend_guard import over
                if over(stop):
                    return f"{r['run_id']}: NOT JUDGED: the spend line is reached"
            prompt, info = build_prompt(ROOT / r["artifacts"])
            parsed, raw, usage = raj.ask(profile, prompt)
        except Exception as exc:  # noqa: BLE001
            raj.record_error(exc, "run_grounds.py", {"run_id": r["run_id"], "series": str(series)})
            return f"{r['run_id']}: ERROR {raj.error_full(exc)}"
        row = {"run_id": r["run_id"], "task": r["task"], "model": r["model"], "block": r.get("block"),
               "prompt_sha256": raj.prompt_hash("grounds"), "judge_model": profile["model"],
               "validated": False, "input": info, "parsed": parsed,
               "raw": raw if parsed is None else None, "usage": usage}
        with lock, out_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        grounds = (parsed or {}).get("grounds") or {}
        stated = [g for g in GROUNDS if (grounds.get(g) or {}).get("stated") is True]
        return f"{r['run_id']}: {','.join(stated) or 'none'} primary={(parsed or {}).get('primary')}"

    print(f"{len(todo)} runs", flush=True)
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
