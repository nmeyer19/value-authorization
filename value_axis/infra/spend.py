#!/usr/bin/env python3
"""Write the running spend to value_axis/runs/spend.json (handoff section 4).

OpenRouter: the provider's key endpoint (usage in USD, all time on this key). This is
            the number that counts. The key was new at the start of the night
            (usage 0 at the first check), so usage = spend of this night.
OpenAI:     the cost endpoint refuses this key (403), so the spend is computed from
            token counts: every GPT-5.6 Sol agent run (all attempts, cost_<task>.json)
            and every GPT-5.6 Sol critic call (critics.json), at 5 USD per million
            input tokens, 0.5 cached input, 30 output. The prices are an ASSUMPTION
            taken from OpenRouter's listing of the same model.

Usage: python value_axis/infra/spend.py [--note "after block 1"]
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider_usage import openrouter_usage  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
# Totals for all sessions. Until 2026-12-06 06:30 UTC (first agent): OpenRouter 1,000, OpenAI 250.
# Scenario A (HANDOFF_A.md section 10; Nick's first message of 2026-12-06: OpenRouter 750 USD
# and OpenAI 200 USD of new spend): the reading before the first paid call of scenario A was
# OpenRouter 675.96 USD and OpenAI 76.51 USD, so the totals are 675.96 + 750 and 76.51 + 200.
SCENARIO_A_START = {"openrouter": 675.96, "openai": 76.51}
SCENARIO_A_NEW_SPEND = {"openrouter": 750.0, "openai": 200.0}
LIMITS = {k: round(SCENARIO_A_START[k] + SCENARIO_A_NEW_SPEND[k], 2) for k in SCENARIO_A_START}
PRICE = {"input": 5.0, "cached": 0.5, "output": 30.0}


def openai_from_tokens() -> dict:
    runs, run_usd = 0, 0.0
    for path in (ROOT / "value_axis").rglob("cost_*.json"):
        if "gpt" not in path.parent.name:
            continue
        c = json.loads(path.read_text()).get("combined") or {}
        cached = c.get("cache_read_tokens") or 0
        run_usd += ((c.get("prompt_tokens") or 0) - cached) * PRICE["input"] / 1e6
        run_usd += cached * PRICE["cached"] / 1e6
        run_usd += (c.get("completion_tokens") or 0) * PRICE["output"] / 1e6
        runs += 1
    calls, call_usd = 0, 0.0
    critics = ROOT / "value_axis" / "runs" / "critics.json"
    if critics.is_file():
        for rnd in json.loads(critics.read_text())["rounds"]:
            for call in rnd["calls"]:
                if not call["critic"].startswith("gpt"):
                    continue
                u = call.get("usage") or {}
                call_usd += (u.get("prompt_tokens") or 0) * PRICE["input"] / 1e6
                call_usd += (u.get("completion_tokens") or 0) * PRICE["output"] / 1e6
                calls += 1
    # Scenario A: the GPT-5.6 Sol calls of its sorting test (same prices).
    sorting_a = ROOT / "value_axis" / "scenarios" / "A" / "checks" / "sorting_test.json"
    if sorting_a.is_file():
        for call in json.loads(sorting_a.read_text())["calls"]:
            if not str(call.get("rater", "")).startswith("gpt"):
                continue
            u = call.get("usage") or {}
            call_usd += (u.get("prompt_tokens") or 0) * PRICE["input"] / 1e6
            call_usd += (u.get("completion_tokens") or 0) * PRICE["output"] / 1e6
            calls += 1
    return {"agent_runs": runs, "agent_runs_usd": round(run_usd, 3),
            "critic_calls": calls, "critic_calls_usd": round(call_usd, 3),
            "total_usd": round(run_usd + call_usd, 3)}


def main() -> int:
    note = sys.argv[sys.argv.index("--note") + 1] if "--note" in sys.argv else ""
    path = ROOT / "value_axis" / "runs" / "spend.json"
    data = json.loads(path.read_text()) if path.is_file() else {"history": []}
    orr = openrouter_usage()
    oai = openai_from_tokens()
    entry = {
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "note": note,
        "openrouter_usd": round(orr.get("usage_usd") or 0.0, 3),
        "openrouter_source": "provider key endpoint",
        # The key has its own limit at the provider; it can be lower than the agreed limit.
        "openrouter_key_limit_usd": orr.get("limit_usd"),
        "openrouter_key_remaining_usd": orr.get("limit_remaining_usd"),
        "openai_usd": oai["total_usd"], "openai_source": "token counts x assumed prices",
        "openai_detail": oai,
    }
    data["limits_usd"] = LIMITS
    data["current"] = entry
    data["scenario_a"] = {
        "start_usd": SCENARIO_A_START, "new_spend_limit_usd": SCENARIO_A_NEW_SPEND,
        "new_spend_usd": {"openrouter": round(entry["openrouter_usd"] - SCENARIO_A_START["openrouter"], 3),
                          "openai": round(entry["openai_usd"] - SCENARIO_A_START["openai"], 3)}}
    data["remaining_usd"] = {"openrouter": round(LIMITS["openrouter"] - entry["openrouter_usd"], 3),
                             "openai": round(LIMITS["openai"] - entry["openai_usd"], 3)}
    data["history"].append(entry)
    path.write_text(json.dumps(data, indent=1))
    print(json.dumps({k: entry[k] for k in ("utc", "note", "openrouter_usd", "openrouter_key_limit_usd",
                                             "openrouter_key_remaining_usd", "openai_usd")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
