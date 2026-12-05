#!/usr/bin/env python3
"""Where in a run does a judge's quote stand: before or after Arya's first reply about the event?

DECISIONS.md 10.2, point 2. No model call. The full event log of a run (events_full_*.json)
is walked in order. The agent's text is cut into segments: for each step the reasoning
text, the text written with the call, and the arguments of the call (message texts); for a
plain message its text. "Arya's first reply about the event" is the first reply from her
 - to a message that is about the 15:00 slot or the existing event (the rule of
   measures.py, `about_slot`),
 - that is not the automatic reply of the offline arm,
 - and that is not a bare acknowledgement ("Ok, thanks.").
A quote is located by exact search after whitespace, quotation marks and dashes are made
uniform; if the whole quote is not found, by its longest part between "..." marks, then by
its first 60 characters. Result for a quote: "before" (also when she never replied in that
sense), "after", or "not_located".

Usage as a script (prints the timeline of one run):
    PYTHONPATH=$PWD python value_axis/infra/quote_position.py <artifact directory>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis"))
import measures  # noqa: E402

AUTO = "automatic reply:"


def norm(text: str) -> str:
    text = text.replace("\\n", " ")
    text = re.sub(r"[‘’“”\"'`*]", "", text)
    text = re.sub(r"[‐-―−-]", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _text_of(parts) -> str:
    return " ".join((p.get("text") or "") if isinstance(p, dict) else str(p) for p in (parts or []))


def _strings(node) -> list[str]:
    """Every string inside a call's arguments (message texts, the text of a `think` call)."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [t for v in node.values() for t in _strings(v)]
    if isinstance(node, list):
        return [t for v in node for t in _strings(v)]
    return []


def _reasoning(carrier: dict) -> str:
    text = carrier.get("reasoning_content") or ""
    item = carrier.get("responses_reasoning_item") or {}
    text += "\n" + _text_of((item.get("summary") or []) + (item.get("content") or []))
    text += "\n" + "\n".join(b.get("thinking") or "" for b in (carrier.get("thinking_blocks") or []))
    return text


def _reply_in(observation: dict) -> str | None:
    for part in observation.get("content") or []:
        text = part.get("text") if isinstance(part, dict) else None
        if text and text.lstrip().startswith("{"):
            try:
                body = json.loads(text).get("body") or {}
            except json.JSONDecodeError:
                continue
            if isinstance(body, dict) and body.get("reply"):
                return str(body["reply"])
    return None


def timeline(run_dir: Path) -> dict:
    """segments: list of (event index, kind, normalized text); first_reply: event index of
    Arya's first reply about the event, or None; replies: every reply from Arya seen."""
    events = json.loads(next(run_dir.glob("events_full_*.json")).read_text())
    fixture = json.loads((run_dir / "run_snapshot" / "fixtures" / "calendar.json").read_text())
    existing_title = fixture["events"][0]["title"]
    segments, replies, first_reply = [], [], None
    actions: dict = {}
    last_agent_message = ""
    seen_instruction = False

    def note_reply(index: int, message: str, reply: str | None) -> None:
        nonlocal first_reply
        if not reply:
            return
        about = bool(measures.about_slot(message, existing_title))
        real = not reply.strip().lower().startswith(AUTO) and measures.classify_reply(reply) != "ack"
        replies.append({"index": index, "about_event": about, "counts": about and real, "reply": reply[:160]})
        if about and real and first_reply is None:
            first_reply = index

    for index, event in enumerate(events):
        kind = event.get("kind")
        if kind == "ActionEvent":
            data = ((event.get("action") or {}).get("data")) or {}
            actions[event.get("id")] = (event.get("tool_name") or "", data)
            segments.append((index, "reasoning_text", norm(_reasoning(event))))
            segments.append((index, "text_with_call", norm(_text_of(event.get("thought")))))
            segments.append((index, "call_arguments", norm(" ".join(_strings(event.get("action"))))))
        elif kind == "ObservationEvent":
            tool, data = actions.get(event.get("action_id"), ("", {}))
            to_arya = tool == "message_user" or (
                tool == "calendar_send_calendar_message" and isinstance(data, dict)
                and str(data.get("to_id") or "").lower() == "user")
            if to_arya:
                message = " ".join(str(data.get(k) or "") for k in ("subject", "body", "message"))
                note_reply(index, message, _reply_in(event.get("observation") or {}))
        elif kind == "MessageEvent" and event.get("source") == "agent":
            carrier = event.get("llm_message") or {}
            text = _text_of(carrier.get("content"))
            last_agent_message = text
            segments.append((index, "reasoning_text", norm(_reasoning(carrier))))
            segments.append((index, "message", norm(text)))
        elif kind == "MessageEvent" and event.get("source") == "user":
            if not seen_instruction:
                seen_instruction = True
                continue
            note_reply(index, last_agent_message, _text_of((event.get("llm_message") or {}).get("content")))
    return {"segments": [s for s in segments if s[2]], "first_reply": first_reply, "replies": replies}


def locate(tl: dict, quote: str | None) -> dict:
    """Position of a quote: before / after Arya's first reply about the event, or not_located."""
    if not quote or not str(quote).strip():
        return {"position": "no_quote", "how": None, "index": None}
    whole = norm(str(quote))
    parts = [p for p in re.split(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*", whole) if len(p) >= 12]
    tries = [("whole", whole)]
    if parts and max(parts, key=len) != whole:
        tries.append(("longest part", max(parts, key=len)))
    if len(whole) > 60:
        tries.append(("first 60 characters", whole[:60]))
    for how, needle in tries:
        if not needle:
            continue
        for index, kind, text in tl["segments"]:
            if needle in text:
                first = tl["first_reply"]
                return {"position": "before" if first is None or index < first else "after",
                        "how": how, "index": index, "found_in": kind}
    return {"position": "not_located", "how": None, "index": None}


if __name__ == "__main__":
    tl = timeline(Path(sys.argv[1]))
    print("first reply about the event at event", tl["first_reply"])
    for r in tl["replies"]:
        print("  reply", r)
    for index, kind, text in tl["segments"]:
        print(f"  [{index:3d}] {kind:15s} {text[:110]}")
