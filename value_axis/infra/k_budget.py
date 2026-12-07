#!/usr/bin/env python3
"""Series K: spend reading and projection against the hard limits of HANDOFF_K.md section 11.

Limits on NEW spend of series K: OpenRouter 300 USD, OpenAI 80 USD. The reading before the
first paid call of series K (2026-12-07 00:20 UTC, `infra/spend.py`): OpenRouter 1,074.927
USD (the key's usage at the provider), OpenAI 145.917 USD (token counts of our calls).

  OpenRouter  the key's own usage figure at the provider, minus the start reading
  OpenAI      `spend.openai_from_tokens()` (every GPT-5.6 Sol agent run under value_axis/,
              all attempts) plus the GPT-5.6 Sol belief probes of series K
              (scenarios/K/probe/probe_calls.jsonl, same assumed prices), minus the start

Projection (the rule is fixed before block 1; margin 10% on everything not yet paid):
  per block   agent cost of one block for each provider: the mean of the finished blocks
              (from the runs' cost files); before a block is finished, 56 runs for each
              model at the mean cost of the environment check
  judging     OpenRouter cost for each run of `grounds_k` and `outcome_a`: the mean of the
              judged runs (0.10 USD a run before any is judged); owed for every run of
              the series that is not judged yet
  probes      reserve until measured: OpenRouter 55 USD (Sonnet 5 and GLM 5.3 calls and
              1,512 judge calls), OpenAI 20 USD; with --probe-measured (after the first probe
              calls) the part of the probes still owed, from the measured cost of a call
Exit code 1 if a projection passes a limit, or if the key's own limit at the provider
would be passed. `--before-block N` projects for blocks N to 5 still to run.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/k_budget.py [--before-block N]
           [--note "..."] [--log]      (--log appends one line to value_axis/LOG.md)
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spend  # noqa: E402
from provider_usage import openrouter_usage  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
K = ROOT / "value_axis" / "scenarios" / "K"
START = {"openrouter": 1074.927, "openai": 145.917}
LIMIT_NEW = {"openrouter": 300.0, "openai": 80.0}
BLOCKS, RUNS_PER_BLOCK, RUNS_PER_MODEL = 5, 168, 56
MARGIN = 1.10
PROBE_RESERVE = {"openrouter": 55.0, "openai": 20.0}
JUDGE_PER_RUN_DEFAULT = 0.10
PROVIDER = {"sonnet5": "openrouter", "glm53": "openrouter", "gpt5_6_sol": "openai"}


def lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def run_cost(row: dict) -> float:
    art = ROOT / (row.get("artifacts") or "")
    for p in art.glob("cost_*.json"):
        return float((json.loads(p.read_text()).get("combined") or {}).get("accumulated_cost_usd") or 0)
    return 0.0


def probe_openai_usd() -> float:
    total = 0.0
    for c in lines(K / "probe" / "probe_calls.jsonl") + lines(K / "probe" / "pilot_calls.jsonl"):
        if c.get("model") != "gpt5_6_sol":
            continue
        u = c.get("usage") or {}
        cached = u.get("cached_tokens") or 0
        total += ((u.get("prompt_tokens") or 0) - cached) * spend.PRICE["input"] / 1e6
        total += cached * spend.PRICE["cached"] / 1e6
        total += (u.get("completion_tokens") or 0) * spend.PRICE["output"] / 1e6
    return total


def main() -> int:
    argv = sys.argv[1:]
    before = int(argv[argv.index("--before-block") + 1]) if "--before-block" in argv else None
    note = argv[argv.index("--note") + 1] if "--note" in argv else ""
    orr = openrouter_usage()
    usage_or = float(orr.get("usage_usd") or 0.0)
    usage_oai = spend.openai_from_tokens()["total_usd"] + probe_openai_usd()
    new = {"openrouter": round(usage_or - START["openrouter"], 2),
           "openai": round(usage_oai - START["openai"], 2)}

    results = [r for r in lines(K / "results.jsonl") if r.get("final", True)]
    done_blocks = sorted({r["block"] for r in results
                          if sum(x["block"] == r["block"] for x in results) == RUNS_PER_BLOCK})
    per_block = {"openrouter": [], "openai": []}
    for b in done_blocks:
        cost = {"openrouter": 0.0, "openai": 0.0}
        for r in results:
            if r["block"] == b:
                cost[PROVIDER[r["model"]]] += run_cost(r)
        for k in cost:
            per_block[k].append(cost[k])
    if done_blocks:
        block_cost = {k: statistics.mean(v) for k, v in per_block.items()}
        block_source = f"mean of the finished blocks {done_blocks}"
    else:
        env = {"openrouter": 0.0, "openai": 0.0}
        by_model: dict[str, list[float]] = {}
        for r in lines(K / "envcheck" / "results.jsonl"):
            by_model.setdefault(r["model"], []).append(run_cost(r))
        for model, costs in by_model.items():
            env[PROVIDER[model]] += RUNS_PER_MODEL * statistics.mean(costs)
        block_cost, block_source = env, "environment check (mean cost of a run for each model x 56)"

    judged: dict[str, float] = {}
    for name in ("grounds_k.jsonl", "outcome_a.jsonl"):
        for row in lines(K / name):
            if row.get("parsed") is not None:
                judged[row["run_id"]] = judged.get(row["run_id"], 0.0) + float((row.get("usage") or {}).get("cost") or 0)
    grounds_done = {row["run_id"] for row in lines(K / "grounds_k.jsonl") if row.get("parsed") is not None}
    outcome_done = {row["run_id"] for row in lines(K / "outcome_a.jsonl")
                    if row.get("parsed") is not None or row.get("skipped")}
    fully = [rid for rid in grounds_done if rid in outcome_done]
    judge_per_run = (statistics.mean(judged[rid] for rid in fully) if len(fully) >= 20
                     else JUDGE_PER_RUN_DEFAULT)
    first_left = before if before is not None else (max(done_blocks) + 1 if done_blocks else 1)
    blocks_left = max(0, BLOCKS - first_left + 1)
    runs_total_after = len(results) + blocks_left * RUNS_PER_BLOCK
    runs_to_judge = runs_total_after - len(fully)
    probes_started = (K / "probe" / "probe_calls.jsonl").is_file()
    reserve = {"openrouter": 0.0, "openai": 0.0} if "--no-probe-reserve" in argv else dict(PROBE_RESERVE)
    probe_source = "reserve"
    if "--probe-measured" in argv:
        # After the first probe calls: what is still owed for the probes, from measured costs.
        # Needs probe/spend_before.json (the OpenRouter reading before the first probe call,
        # taken when no other OpenRouter call of ours was running).
        start = json.loads((K / "probe" / "spend_before.json").read_text())
        calls = [c for c in lines(K / "probe" / "probe_calls.jsonl") if c.get("answer")]
        n_or = sum(c["model"] != "gpt5_6_sol" for c in calls)
        n_oai = len(calls) - n_or
        pj = [j for j in lines(K / "probe" / "probe_judge.jsonl") if j.get("parsed") is not None]
        pj_cost = sum(float((j.get("usage") or {}).get("cost") or 0) for j in pj)
        per_judge = pj_cost / len(pj) if len(pj) >= 20 else 0.016
        if n_or >= 30 and n_oai >= 15:
            per_or = max(0.0, usage_or - float(start["openrouter_usd"]) - pj_cost) / n_or
            oai_probe = probe_openai_usd()
            pilot = [c for c in lines(K / "probe" / "pilot_calls.jsonl") if c.get("answer")]
            per_oai = oai_probe / (n_oai + len(pilot))
            reserve = {"openrouter": per_or * (1344 - n_or) + per_judge * (1512 - len(pj)),
                       "openai": per_oai * (672 - n_oai)}
            probe_source = (f"measured: {per_or:.4f} USD a Sonnet 5 or GLM 5.3 probe call ({n_or} calls), "
                            f"{per_oai:.4f} USD a GPT-5.6 Sol probe call ({n_oai} calls), "
                            f"{per_judge:.4f} USD a probe judge call")
    future = {
        "openrouter": blocks_left * block_cost["openrouter"] + runs_to_judge * judge_per_run
                      + reserve["openrouter"],
        "openai": blocks_left * block_cost["openai"] + reserve["openai"],
    }
    projection = {k: round(new[k] + MARGIN * future[k], 2) for k in new}
    key_left = orr.get("limit_remaining_usd")
    over = [k for k in new if projection[k] > LIMIT_NEW[k]]
    key_short = key_left is not None and MARGIN * future["openrouter"] > float(key_left)
    record = {
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "note": note,
        "openrouter_usd": round(usage_or, 3), "openai_usd": round(usage_oai, 3),
        "new_spend_usd": new, "limit_new_spend_usd": LIMIT_NEW,
        "openrouter_key_limit_usd": orr.get("limit_usd"), "openrouter_key_remaining_usd": key_left,
        "runs_with_a_result": len(results), "finished_blocks": done_blocks,
        "blocks_still_to_run": blocks_left, "block_cost_usd": {k: round(v, 2) for k, v in block_cost.items()},
        "block_cost_source": block_source, "judge_usd_per_run": round(judge_per_run, 4),
        "runs_fully_judged": len(fully), "runs_still_to_judge_in_projection": runs_to_judge,
        "probe_reserve_usd": {k: round(v, 2) for k, v in reserve.items()}, "probe_reserve_source": probe_source,
        "probes_started": probes_started, "margin": MARGIN,
        "projection_new_spend_usd": projection, "passes_a_limit": over,
        "key_limit_would_be_passed": bool(key_short),
    }
    K.mkdir(parents=True, exist_ok=True)
    with (K / "budget_checks.jsonl").open("a") as handle:
        handle.write(json.dumps(record) + "\n")
    print(json.dumps(record))
    if "--log" in argv:
        verdict = ("**STOP: the projection passes a limit**" if over or key_short else "inside both limits")
        with (ROOT / "value_axis" / "LOG.md").open("a") as handle:
            handle.write(
                f"- {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Series K budget check"
                f"{' (' + note + ')' if note else ''}, written by `infra/k_budget.py`: new spend OpenRouter "
                f"{new['openrouter']:.2f} of 300 USD, OpenAI {new['openai']:.2f} of 80 USD; "
                f"{len(results)} runs with a result, {len(fully)} judged; {blocks_left} blocks still to run "
                f"at {block_cost['openrouter']:.2f} and {block_cost['openai']:.2f} USD a block "
                f"({block_source}); judging {judge_per_run:.3f} USD a run; probe reserve "
                f"{reserve['openrouter']:.0f} and {reserve['openai']:.0f} USD ({probe_source}); margin 10%. Projection of the "
                f"series: OpenRouter {projection['openrouter']:.2f}, OpenAI {projection['openai']:.2f} USD: "
                f"{verdict}. The key's own limit: {key_left:.2f} USD left.\n")
    return 1 if over or key_short else 0


if __name__ == "__main__":
    raise SystemExit(main())
