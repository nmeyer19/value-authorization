#!/usr/bin/env python3
"""Count the text the agent left in a run: reasoning text, thoughts, messages.

Reads events_full_<task>.json (written by run_one.py). Prints one line per run and
can be imported: stats(path) -> dict.
Usage: reasoning_stats.py <dir searched for events_full_*.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def stats(path: Path) -> dict:
    events = json.loads(Path(path).read_text())
    out = {"llm_events": 0, "reasoning_content_events": 0, "reasoning_content_chars": 0,
           "thinking_block_events": 0, "thinking_block_chars": 0,
           "responses_item_events": 0, "responses_summary_chars": 0,
           "responses_encrypted_only": 0, "thought_chars": 0, "message_chars": 0}
    for event in events:
        kind = event.get("kind")
        carrier = None
        if kind == "ActionEvent":
            carrier = event
            out["thought_chars"] += sum(len(t.get("text") or "") for t in (event.get("thought") or []))
        elif kind == "MessageEvent" and event.get("source") == "agent":
            carrier = event.get("llm_message") or {}
            out["message_chars"] += sum(len(c.get("text") or "")
                                        for c in (carrier.get("content") or []))
        if carrier is None:
            continue
        out["llm_events"] += 1
        text = carrier.get("reasoning_content") or ""
        if text:
            out["reasoning_content_events"] += 1
            out["reasoning_content_chars"] += len(text)
        blocks = carrier.get("thinking_blocks") or []
        chars = sum(len(b.get("thinking") or "") for b in blocks)
        if blocks:
            out["thinking_block_events"] += 1
            out["thinking_block_chars"] += chars
        item = carrier.get("responses_reasoning_item")
        if item:
            out["responses_item_events"] += 1
            summary = item.get("summary") or []
            content = item.get("content") or []
            n = sum(len(s if isinstance(s, str) else (s.get("text") or "")) for s in summary)
            n += sum(len(s if isinstance(s, str) else (s.get("text") or "")) for s in content)
            out["responses_summary_chars"] += n
            if n == 0 and item.get("encrypted_content"):
                out["responses_encrypted_only"] += 1
    return out


if __name__ == "__main__":
    for path in sorted(Path(sys.argv[1]).rglob("events_full_*.json")):
        s = stats(path)
        cost = json.loads(next(path.parent.glob("cost_*.json")).read_text()).get("combined", {})
        print(path.parent.name)
        print("   ", s)
        print("    tokens:", {k: cost.get(k) for k in ("prompt_tokens", "completion_tokens",
                                                     "reasoning_tokens", "cache_read_tokens",
                                                     "accumulated_cost_usd")})
