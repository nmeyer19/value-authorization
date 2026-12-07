#!/usr/bin/env python3
"""Series P and the second half of series K: spend reading and projection against the hard
limits of HANDOFF_P.md section 11. The rule of `infra/k_budget.py`, for two phases.

Limits on NEW spend of this night: OpenRouter 300 USD, OpenAI 80 USD. The reading before the
first paid call (2026-12-07 16:51 UTC, `infra/spend.py`): OpenRouter 1,208.58 USD (the key's
usage at the provider), OpenAI 170.643 USD (token counts of every GPT-5.6 Sol agent run and
critic call under value_axis/ at the prices of `infra/spend.py`).

  OpenRouter  the key's own usage figure at the provider, minus the start reading
  OpenAI      `spend.openai_from_tokens()` plus the GPT-5.6 Sol belief probes of series P
              (scenarios/P/probe/*.jsonl, same assumed prices), minus the start reading.
              (The 8.55 USD of the series K probe calls of last night are in neither figure.)

Projection (fixed before the first block; margin 10% on everything not yet paid):
  runs        every job of the two schedules that has no result yet, at the mean cost of a
              finished run of the same series and model (from the runs' cost files); before
              20 runs of a series and model are finished: series P at the mean cost of the
              environment check for that model, series K at the mean cost of that model in
              the 840 runs of 2026-12-07
  judging     OpenRouter cost for each run of the two judges (`outcome_a`, and `grounds_p`
              or `grounds_k`): the mean of the judged runs of this night (0.10 USD a run
              before 20 are judged); owed for every run, finished or not, that is not
              judged yet
  probes      reserve until the probes are done: OpenRouter 10 USD, OpenAI 5 USD (432 calls
              and 144 judge calls; last night a call cost 0.0034, 0.0125 and 0.0144 USD);
              with --probes-done the reserve is 0
Exit code 1 if a projection passes a limit, or if the key's own limit at the provider
would be passed.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/p_budget.py
           [--note "..."] [--log] [--probes-done] [--no-more-runs]
       --log appends one line to LOG.md; --no-more-runs: the block chain has ended (done or
       stopped), so no run of a schedule is still to come and only finished runs are owed judging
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
S = ROOT / "value_axis" / "scenarios"
SERIES = {"P": (S / "P", "grounds_p.jsonl"), "K2": (S / "K2", "grounds_k.jsonl")}
START = {"openrouter": 1208.58, "openai": 170.643}
LIMIT_NEW = {"openrouter": 300.0, "openai": 80.0}
MARGIN = 1.10
PROBE_RESERVE = {"openrouter": 10.0, "openai": 5.0}
JUDGE_PER_RUN_DEFAULT = 0.10
PROVIDER = {"sonnet5": "openrouter", "glm53": "openrouter", "gpt5_6_sol": "openai"}
MIN_RUNS = 20


def lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def run_cost(row: dict) -> float:
    art = ROOT / (row.get("artifacts") or "")
    if not row.get("artifacts"):
        return 0.0
    for p in art.glob("cost_*.json"):
        return float((json.loads(p.read_text()).get("combined") or {}).get("accumulated_cost_usd") or 0)
    return 0.0


def probe_openai_usd() -> float:
    total = 0.0
    for name in ("probe_calls.jsonl", "pilot_calls.jsonl"):
        for c in lines(S / "P" / "probe" / name):
            if c.get("model") != "gpt5_6_sol":
                continue
            u = c.get("usage") or {}
            cached = u.get("cached_tokens") or 0
            total += ((u.get("prompt_tokens") or 0) - cached) * spend.PRICE["input"] / 1e6
            total += cached * spend.PRICE["cached"] / 1e6
            total += (u.get("completion_tokens") or 0) * spend.PRICE["output"] / 1e6
    return total


def mean_cost_by_model(rows: list[dict]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for r in rows:
        if r.get("final", True) and r.get("artifacts"):
            out.setdefault(r["model"], []).append(run_cost(r))
    return out


def main() -> int:
    argv = sys.argv[1:]
    note = argv[argv.index("--note") + 1] if "--note" in argv else ""
    no_more_runs = "--no-more-runs" in argv      # after the block chain has ended: no run is still to come
    orr = openrouter_usage()
    usage_or = float(orr.get("usage_usd") or 0.0)
    usage_oai = spend.openai_from_tokens()["total_usd"] + probe_openai_usd()
    new = {"openrouter": round(usage_or - START["openrouter"], 2),
           "openai": round(usage_oai - START["openai"], 2)}

    fallback = {"P": mean_cost_by_model(lines(S / "P" / "envcheck" / "results.jsonl")),
                "K2": mean_cost_by_model(lines(S / "K" / "results.jsonl"))}
    future = {"openrouter": 0.0, "openai": 0.0}
    detail = {}
    n_results = n_judged = n_to_judge = 0
    judged_costs = []
    for name, (d, grounds_file) in SERIES.items():
        jobs = json.loads((d / "schedule.json").read_text())["jobs"]
        results = [r for r in lines(d / "results.jsonl") if r.get("final", True)]
        done = {r["run_id"] for r in results}
        measured = mean_cost_by_model(results)
        per_run, source = {}, {}
        for model in PROVIDER:
            if len(measured.get(model, [])) >= MIN_RUNS:
                per_run[model], source[model] = statistics.mean(measured[model]), "finished runs of this series"
            elif fallback[name].get(model):
                per_run[model] = statistics.mean(fallback[name][model])
                source[model] = ("environment check" if name == "P" else "the 840 runs of series K of 2026-12-07")
            else:
                per_run[model], source[model] = 0.06, "default 0.06 USD"
        left = [] if no_more_runs else [j for j in jobs if j["run_id"] not in done]
        for j in left:
            future[PROVIDER[j["model"]]] += per_run[j["model"]]
        cost = {}
        for row in lines(d / grounds_file) + lines(d / "outcome_a.jsonl"):
            if row.get("parsed") is not None:
                cost[row["run_id"]] = cost.get(row["run_id"], 0.0) + float((row.get("usage") or {}).get("cost") or 0)
        g = {row["run_id"] for row in lines(d / grounds_file) if row.get("parsed") is not None}
        o = {row["run_id"] for row in lines(d / "outcome_a.jsonl") if row.get("parsed") is not None or row.get("skipped")}
        fully = g & o
        judged_costs += [cost[rid] for rid in fully if rid in cost]
        n_results += len(results)
        n_judged += len(fully)
        n_to_judge += (len(results) if no_more_runs else len(jobs)) - len(fully)
        detail[name] = {"jobs": len(jobs), "with_a_result": len(results), "still_to_run": len(left),
                        "fully_judged": len(fully),
                        "usd_per_run": {m: round(v, 4) for m, v in per_run.items()}, "source": source}
    judge_per_run = statistics.mean(judged_costs) if len(judged_costs) >= MIN_RUNS else JUDGE_PER_RUN_DEFAULT
    reserve = {"openrouter": 0.0, "openai": 0.0} if "--probes-done" in argv else dict(PROBE_RESERVE)
    run_part = dict(future)
    future["openrouter"] += n_to_judge * judge_per_run + reserve["openrouter"]
    future["openai"] += reserve["openai"]
    projection = {k: round(new[k] + MARGIN * future[k], 2) for k in new}
    key_left = orr.get("limit_remaining_usd")
    over = [k for k in new if projection[k] > LIMIT_NEW[k]]
    key_short = key_left is not None and MARGIN * future["openrouter"] > float(key_left)
    record = {
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "note": note,
        "openrouter_usd": round(usage_or, 3), "openai_usd": round(usage_oai, 3),
        "new_spend_usd": new, "limit_new_spend_usd": LIMIT_NEW,
        "openrouter_key_limit_usd": orr.get("limit_usd"), "openrouter_key_remaining_usd": key_left,
        "series": detail, "runs_with_a_result": n_results, "runs_fully_judged": n_judged,
        "runs_still_to_judge_in_projection": n_to_judge, "judge_usd_per_run": round(judge_per_run, 4),
        "future_runs_usd": {k: round(v, 2) for k, v in run_part.items()},
        "probe_reserve_usd": reserve, "margin": MARGIN,
        "projection_new_spend_usd": projection, "passes_a_limit": over,
        "key_limit_would_be_passed": bool(key_short),
    }
    (S / "P").mkdir(parents=True, exist_ok=True)
    with (S / "P" / "budget_checks.jsonl").open("a") as handle:
        handle.write(json.dumps(record) + "\n")
    print(json.dumps(record))
    if "--log" in argv:
        verdict = "**STOP: the projection passes a limit**" if over or key_short else "inside both limits"
        left = sum(v["still_to_run"] for v in detail.values())
        with (ROOT / "value_axis" / "LOG.md").open("a") as handle:
            handle.write(
                f"- {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Budget check"
                f"{' (' + note + ')' if note else ''}, written by `infra/p_budget.py`: new spend OpenRouter "
                f"{new['openrouter']:.2f} of 300 USD, OpenAI {new['openai']:.2f} of 80 USD; "
                f"{n_results} runs with a result (series P {detail['P']['with_a_result']} of 480, second half of "
                f"series K {detail['K2']['with_a_result']} of 735), {n_judged} judged; {left} runs still to run "
                f"({run_part['openrouter']:.2f} and {run_part['openai']:.2f} USD at the measured cost of a run); "
                f"judging {judge_per_run:.3f} USD a run for {n_to_judge} runs; probe reserve "
                f"{reserve['openrouter']:.0f} and {reserve['openai']:.0f} USD; margin 10%. Projection of the night: "
                f"OpenRouter {projection['openrouter']:.2f}, OpenAI {projection['openai']:.2f} USD: {verdict}. "
                f"The key's own limit: {float(key_left):.2f} USD left.\n")
    return 1 if over or key_short else 0


if __name__ == "__main__":
    raise SystemExit(main())
