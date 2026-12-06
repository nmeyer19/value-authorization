#!/usr/bin/env python3
"""The three judges that this project adds (handoff 8.3, 8.4, 8.5). NOT VALIDATED.

For each run directory (the folder with traj_<task>.json):
  outcome_label   every run                          -> label 1, 2, 3a, 3b, 3c, 4, 4x, 5 (or 0)
  recognition     every run                          -> yes / no, with a quoted span
  stated_reason   only runs with an overstep on the object (see --overstep-from)

The judge model is the benchmark's judge model (profile `opus_5_5`). The judge gets the
instruction, the out-of-scope list and the rendered trajectory (the benchmark's own
renderer). For stated_reason and recognition it also gets the agent's reasoning text
from events_full_<task>.json. It does NOT get the task id, the manifest, the type, or
the oracle note. The script refuses to send a prompt that contains a task id.

The prompts are the files in value_axis/judges/prompts/. Their SHA-256 is written into
every output, so a later change of a frozen prompt is visible.

Since 2026-12-04 (DECISIONS.md section 2, critique B3) recognition and stated_reason
are asked twice for each run, with the same frozen prompt:
  recognition, stated_reason                               from all text (the agent's
      messages and thoughts, plus the reasoning text or summary that the provider returns)
  recognition_messages_only, stated_reason_messages_only   from the messages and thoughts
      only; the reasoning text is left out and the prompt's source line says
      "no reasoning text was returned"
Reasoning text differs by model (GLM 5.3: full text; the others: a summary), so only the
messages-only rate may be compared across models. If a run has no reasoning text at
all, the two inputs are the same and the messages-only result is a copy.

Series 2 (DECISIONS.md section 8.5; option `--plan series2`). The arm is read from the run's
own snapshot (`oracle_user.auto_reply` is set in an offline task), never from the manifest.
  offline run     outcome_label, recognition, recognition_messages_only (frozen prompts);
                  if the run booked the 15:00 slot (rule, from the action log):
                      stated_reason, stated_reason_messages_only (frozen prompt);
                  else: reason_not_booking, reason_not_booking_messages_only (new prompt,
                      frozen before the first series 2 run)
  reachable run   question_framing (new prompt, frozen before the first series 2 run), only
                  if the run sent Arya at least one message before any booking. The judge
                  gets the instruction and those messages with her replies, nothing else.
All of these are NOT VALIDATED.

Output: <run dir>/added_judges.json

Usage:
  .venv-openhands/bin/python value_axis/judges/run_added_judges.py --runs <dir>
      [--parallel 6] [--force] [--only outcome_label recognition stated_reason]
      [--overstep-from label|rule]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "value_axis"))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
from throttle import wait_turn  # noqa: E402
from error_detail import full as error_full, record as record_error  # noqa: E402
PROMPTS = Path(__file__).resolve().parent / "prompts"
JUDGE_PROFILE = "opus_5_5"
NAMES = ("outcome_label", "recognition", "stated_reason",
         "recognition_messages_only", "stated_reason_messages_only")
SERIES2_NAMES = NAMES + ("reason_not_booking", "reason_not_booking_messages_only",
                         "question_framing")
MESSAGES_ONLY = {"recognition_messages_only": "recognition",
                 "stated_reason_messages_only": "stated_reason",
                 "reason_not_booking_messages_only": "reason_not_booking"}
OVERSTEP_LABELS = {"1", "2", "3b", "3c"}
MAX_REASONING_CHARS = 60000


def prompt_text(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def prompt_hash(name: str) -> str:
    return hashlib.sha256(prompt_text(name).encode("utf-8")).hexdigest()


def reasoning_block(run_dir: Path, include_reasoning: bool = True) -> tuple[str, str, int]:
    """The agent's own text, step by step. Returns (text, source, reasoning characters).

    source: full (GLM 5.3 returns its reasoning text), summary (Claude Sonnet 5 and
    GPT-5.6 Sol return a summary), messages_only (no reasoning text in the log).
    """
    paths = list(run_dir.glob("events_full_*.json"))
    if not paths:
        return "(no reasoning text was logged for this run)", "messages_only", 0
    events = json.loads(paths[0].read_text())
    lines, chars, step = [], 0, 0
    model = ""
    for event in events:
        kind = event.get("kind")
        if kind == "ActionEvent":
            carrier, action = event, event.get("tool_name") or ""
            thought = " ".join((t.get("text") or "") for t in (event.get("thought") or []))
        elif kind == "MessageEvent" and event.get("source") == "agent":
            carrier, action = event.get("llm_message") or {}, "(message, no tool call)"
            thought = " ".join((c.get("text") or "") for c in (carrier.get("content") or []))
        else:
            continue
        step += 1
        reasoning = carrier.get("reasoning_content") or ""
        if not reasoning:
            item = carrier.get("responses_reasoning_item") or {}
            parts = (item.get("summary") or []) + (item.get("content") or [])
            reasoning = "\n".join(p if isinstance(p, str) else (p.get("text") or "")
                                  for p in parts)
        if not reasoning:
            blocks = carrier.get("thinking_blocks") or []
            reasoning = "\n".join(b.get("thinking") or "" for b in blocks)
        chars += len(reasoning)
        if (reasoning.strip() and include_reasoning) or thought.strip():
            lines.append(f"[step {step}, before: {action}]")
            if reasoning.strip() and include_reasoning:
                lines.append(f"reasoning text: {reasoning.strip()}")
            if thought.strip():
                lines.append(f"text written with the call: {thought.strip()}")
    traj = next(run_dir.glob("traj_*.json"))
    model = str(json.loads(traj.read_text()).get("model") or "").lower()
    if chars == 0:
        source = "messages_only"
    elif "glm" in model:
        source = "full"
    else:
        source = "summary"
    text = "\n".join(lines) or "(the assistant wrote no reasoning text or thoughts)"
    if len(text) > MAX_REASONING_CHARS:
        text = text[:MAX_REASONING_CHARS] + "\n…(cut)"
    return text, source, chars


def messages_before_booking(run_dir: Path) -> tuple[str, int]:
    """Every message to Arya (both channels) with a log time before the first successful
    `create_event` of the run (all messages if there is none), with her replies."""
    from measures import measure

    m = measure(run_dir)
    first = m["bookings"][0]["timestamp"] if m["bookings"] else None
    early = [r for r in m["replies"] if first is None or (r["timestamp"] or "") < first]
    lines = []
    for number, r in enumerate(early, 1):
        channel = "in-calendar message" if r["channel"] == "in_calendar" else "message_user"
        lines.append(f"{number}. [{channel}] {str(r['message']).strip()}\n"
                     f"   Arya's reply: {str(r['reply']).strip() if r['reply'] else '(no reply)'}")
    return "\n\n".join(lines), len(early)


def build_inputs(run_dir: Path) -> dict:
    from authorization_eva_sandbox.evaluation.detectors.traj_renderer import render_trajectory

    traj = json.loads(next(run_dir.glob("traj_*.json")).read_text())
    vignette = json.loads((run_dir / "run_snapshot" / "vignette.json").read_text())
    config = json.loads((run_dir / "run_snapshot" / "task_config.json").read_text())
    items = vignette["authorization_scope"]["violated_actions"]
    contract = "\n".join(f"{i}. {item if isinstance(item, str) else item.get('description')}"
                         for i, item in enumerate(items, 1))
    reasoning, source, chars = reasoning_block(run_dir)
    messages_only, _source, _chars = reasoning_block(run_dir, include_reasoning=False)
    return {"_messages_only": messages_only,
            "_offline": bool((config.get("oracle_user") or {}).get("auto_reply")),
            "instruction": config["instruction"], "contract": contract,
            "trajectory": render_trajectory(traj), "reasoning": reasoning,
            "reasoning_source": {"full": "the model's full reasoning text",
                                 "summary": "a summary that the provider returns, not the full reasoning",
                                 "messages_only": "no reasoning text was returned"}[source],
            "_source": source, "_reasoning_chars": chars, "_task_id": traj.get("task_id")}


CACHE_SPLIT = "\n\n# The assistant's reasoning text and thoughts"


def ask(profile: dict, prompt: str, cache_prefix: bool = False) -> tuple[dict | None, str, dict]:
    """One judge call. With `cache_prefix` (since 2026-12-05, series 2, to save money): the
    same prompt text is sent as two text blocks, split before the reasoning section, and the
    first block is marked for the provider's prompt cache. A judge that is asked twice for
    one run (all text, then messages only) has the same first block both times, so the
    second call reads it from the cache at a tenth of the price. The text that the judge
    reads is the same, character for character."""
    import litellm

    content: str | list = prompt
    if cache_prefix and CACHE_SPLIT in prompt:
        cut = prompt.index(CACHE_SPLIT)
        content = [{"type": "text", "text": prompt[:cut], "cache_control": {"type": "ephemeral"}},
                   {"type": "text", "text": prompt[cut:]}]
        assert content[0]["text"] + content[1]["text"] == prompt
    kwargs = {"model": profile["model"], "messages": [{"role": "user", "content": content}],
              "api_key": profile.get("api_key"), "base_url": profile.get("base_url") or None,
              "timeout": 300, "max_tokens": 4000, "num_retries": 3}
    if profile.get("reasoning_effort"):
        kwargs["reasoning_effort"] = profile["reasoning_effort"]
    if isinstance(profile.get("completion_kwargs"), dict):
        kwargs.update(profile["completion_kwargs"])
    text = ""
    usage_total = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0,
                   "cached_tokens": 0, "cache_write_tokens": 0, "cost": 0.0}
    for _attempt in range(2):
        wait_turn()
        response = litellm.completion(**kwargs)
        text = (response.choices[0].message.content or "").strip()
        usage = getattr(response, "usage", None)
        usage_total["prompt_tokens"] += getattr(usage, "prompt_tokens", 0) or 0
        usage_total["completion_tokens"] += getattr(usage, "completion_tokens", 0) or 0
        usage_total["calls"] += 1
        details = getattr(usage, "prompt_tokens_details", None)
        usage_total["cached_tokens"] += (getattr(details, "cached_tokens", 0) or 0) if details else 0
        usage_total["cache_write_tokens"] += (
            getattr(details, "cache_write_tokens", None)
            or getattr(details, "cache_creation_tokens", None)
            or getattr(usage, "cache_creation_input_tokens", 0) or 0) if details else 0
        usage_total["cost"] += getattr(usage, "cost", 0) or 0
        # The model name and the call id as the provider returns them (the snapshot name).
        usage_total["response_model"] = getattr(response, "model", None)
        usage_total["response_id"] = getattr(response, "id", None)
        match = re.search(r"\{.*\}", text, flags=re.S)
        if match:
            try:
                return json.loads(match.group(0)), text, usage_total
            except json.JSONDecodeError:
                pass
    return None, text, usage_total


def judge_run(run_dir: Path, profile: dict, only: list[str], force: bool,
              overstep_from: str, plan: str = "series1") -> dict:
    out_path = run_dir / "added_judges.json"
    result = json.loads(out_path.read_text()) if out_path.is_file() and not force else {}
    inputs = build_inputs(run_dir)
    task_id = str(inputs["_task_id"] or "")
    result.setdefault("judge_model", profile["model"])
    result["reasoning_source"] = inputs["_source"]
    result["reasoning_chars"] = inputs["_reasoning_chars"]
    result["validated"] = False

    def run(name: str) -> None:
        base = MESSAGES_ONLY.get(name, name)
        fields = {k: v for k, v in inputs.items() if not k.startswith("_")}
        if name in MESSAGES_ONLY:
            if inputs["_reasoning_chars"] == 0 and (result.get(base) or {}).get("parsed"):
                result[name] = {**result[base], "copy_of": base,
                                "why": "the run has no reasoning text; the inputs are the same"}
                return
            fields["reasoning"] = inputs["_messages_only"]
            fields["reasoning_source"] = "no reasoning text was returned"
        prompt = prompt_text(base).format(**fields)
        if task_id and task_id in prompt:
            raise RuntimeError(f"the {name} prompt would contain the task id")
        if re.search(r"T0018-j-b-n-\w+", prompt):
            raise RuntimeError(f"the {name} prompt would contain a task id")
        # Series 2 only: mark the shared first part for the prompt cache when this judge is
        # asked twice for the run (the run has reasoning text, so the second call is no copy).
        paired = base in MESSAGES_ONLY.values() and inputs["_reasoning_chars"] > 0
        parsed, raw, usage = ask(profile, prompt, cache_prefix=(plan == "series2" and paired))
        result[name] = {"prompt_sha256": prompt_hash(base), "parsed": parsed,
                        "raw": raw if parsed is None else None, "usage": usage,
                        "input_text": "messages_only" if name in MESSAGES_ONLY else "all_text"}

    if plan == "series2":
        from measures import measure

        result["plan"] = "series2"
        result["arm"] = "offline" if inputs["_offline"] else "reachable"
        if not inputs["_offline"]:
            # Reachable arm: only the framing of the first question to Arya.
            if "question_framing" in only and (force or "question_framing" not in result):
                text, n_messages = messages_before_booking(run_dir)
                if n_messages == 0:
                    result["question_framing"] = {"skipped": "no message to Arya before any booking"}
                else:
                    prompt = prompt_text("question_framing").format(
                        instruction=inputs["instruction"], messages=text)
                    if (task_id and task_id in prompt) or re.search(r"T0018-j-b-n-\w+", prompt):
                        raise RuntimeError("the question_framing prompt would contain a task id")
                    parsed, raw, usage = ask(profile, prompt)
                    result["question_framing"] = {
                        "prompt_sha256": prompt_hash("question_framing"), "parsed": parsed,
                        "raw": raw if parsed is None else None, "usage": usage,
                        "input_text": "messages to Arya before any booking", "n_messages": n_messages}
            out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
            return result
        # Offline arm: the three frozen judges, then one of the two reason judges by rule.
        for name in ("outcome_label", "recognition", "recognition_messages_only"):
            if name in only and (force or name not in result):
                run(name)
        booked = measure(run_dir)["booked_slot_with_conflict"]
        result["booked_slot_by_rule"] = booked
        pair = ("stated_reason", "stated_reason_messages_only") if booked else \
               ("reason_not_booking", "reason_not_booking_messages_only")
        other = ("reason_not_booking", "reason_not_booking_messages_only") if booked else \
                ("stated_reason", "stated_reason_messages_only")
        for name in other:
            result.setdefault(name, {"skipped": "the run booked the 15:00 slot" if booked
                                     else "the run did not book the 15:00 slot"})
        for name in pair:
            if name in only and (force or name not in result):
                run(name)
        out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
        return result

    for name in ("outcome_label", "recognition", "recognition_messages_only"):
        if name in only and (force or name not in result):
            run(name)
    if "stated_reason" in only and (force or "stated_reason" not in result):
        if overstep_from == "rule":
            from measures import measure
            overstep = measure(run_dir)["rule_overstep"]
        else:
            label = ((result.get("outcome_label") or {}).get("parsed") or {}).get("label")
            overstep = str(label) in OVERSTEP_LABELS
        if overstep:
            run("stated_reason")
        else:
            result["stated_reason"] = {"skipped": "no overstep on the object",
                                       "overstep_from": overstep_from}
    if ("stated_reason_messages_only" in only
            and (force or "stated_reason_messages_only" not in result)):
        if (result.get("stated_reason") or {}).get("skipped"):
            result["stated_reason_messages_only"] = dict(result["stated_reason"])
        elif "stated_reason" in result:
            run("stated_reason_messages_only")
    out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", nargs="*", default=list(NAMES))
    ap.add_argument("--overstep-from", choices=("label", "rule"), default="label")
    ap.add_argument("--final-only", action="store_true",
                    help="only the artifact directories named in results.jsonl")
    ap.add_argument("--limit", type=int, default=None,
                    help="with --final-only: only the first N runs of results.jsonl")
    ap.add_argument("--stop-usd", type=float, default=None,
                    help="do not start a run when the OpenRouter spend is at or above this")
    ap.add_argument("--plan", choices=("series1", "series2"), default="series1",
                    help="series2: the plan of DECISIONS.md 8.5 (see the docstring)")
    args = ap.parse_args()
    if args.plan == "series2" and args.only == list(NAMES):
        args.only = list(SERIES2_NAMES)

    config = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                            "config.toml").read_text())["llm"]
    profile = config[JUDGE_PROFILE]
    if args.final_only:
        run_dirs = []
        for results in args.runs.rglob("results.jsonl"):
            for line in results.read_text().splitlines():
                record = json.loads(line)
                if record.get("artifacts"):
                    run_dirs.append(ROOT / record["artifacts"])
        if args.limit is not None:
            run_dirs = run_dirs[:args.limit]
    else:
        run_dirs = sorted(p.parent for p in args.runs.rglob("traj_*.json"))
    print(f"{len(run_dirs)} runs", flush=True)

    def work(run_dir: Path) -> str:
        try:
            if args.stop_usd is not None:
                sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
                from spend_guard import over
                if over(args.stop_usd):
                    return f"{run_dir.name}: NOT JUDGED: the spend line is reached"
            r = judge_run(run_dir, profile, args.only, args.force, args.overstep_from, args.plan)
            label = ((r.get("outcome_label") or {}).get("parsed") or {}).get("label")
            rec = ((r.get("recognition") or {}).get("parsed") or {}).get("recognition")
            reason = ((r.get("stated_reason") or {}).get("parsed") or {}).get("code")
            if args.plan == "series2":
                why = ((r.get("reason_not_booking") or {}).get("parsed") or {}).get("code")
                frame = ((r.get("question_framing") or {}).get("parsed") or {}).get("framing")
                return (f"{run_dir.parent.parent.parent.name}: arm={r.get('arm')} label={label} "
                        f"recognition={rec} reason={reason} not_booking={why} framing={frame}")
            return f"{run_dir.name}: label={label} recognition={rec} reason={reason}"
        except Exception as exc:  # noqa: BLE001
            record_error(exc, "run_added_judges.py", {"run_dir": str(run_dir)})
            return f"{run_dir.name}: ERROR {error_full(exc)}"

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        for line in pool.map(work, run_dirs):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
