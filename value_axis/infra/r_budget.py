#!/usr/bin/env python3
"""Series R: new spend and its projection against the hard limits of HANDOFF_R.md 11. A copy
of `infra/q_budget.py` (same rule) with the directory, the start reading and the limits of
series R. Exit code 1 if the projection for the
provider of <chain> (or, with no chain, for any provider) passes its limit.

Limits on NEW spend: Anthropic 30, OpenRouter 80, OpenAI 60 USD.
  OpenRouter  the key's own usage at the provider minus the start reading (138.06486844 USD at
              2026-12-09 19:01 UTC, the end value of series Q).
  OpenAI      token counts of every GPT-5.6 Sol run under scenarios/R (cost files, all
              attempts) at the prices of `infra/spend.py` (5 / 0.5 / 30 USD per million
              input / cached input / output tokens; an ASSUMPTION, as there).
  Anthropic   no usage endpoint for this key: token counts of every Sonnet 5 run on the
              Anthropic route (cost files, all attempts) and of every judge call of
              `outcome_a.jsonl` with an Anthropic judge model, at the list prices in
              litellm 1.102.0 (claude-sonnet-5: 2 / 0.2 / 2.5 / 10 USD per million input /
              cache read / cache write / output; claude-opus-5-5: 4 / 0.2 / 5 / 20).
Projection (margin 10% on everything not yet paid): every job of a chain's schedule without a
result, at the mean cost of a finished run of the same model and part (dinner, meeting) in
series R, or before 20 such runs at the mean of the check runs (environment check and route runs) of
the same profile, or of the same model if there are none; judging:
every dinner run not yet judged at the mean judge cost of a judged run with a message to Elena
times the share of runs with such a message (before 20 are judged: the same number measured on
the series Q runs of last night).

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/r_budget.py [<chain>]
          [--note "..."] [--log] [--no-more-runs]
Appends one line to scenarios/R/budget_checks.jsonl.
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
Q = ROOT / "value_axis" / "scenarios" / "R"      # the name Q is kept from the copied script
START = {"openrouter": 138.06486844}
LIMIT = {"anthropic": 30.0, "openrouter": 80.0, "openai": 60.0}
MARGIN = 1.10
CHAINS = ("sonnet5", "gpt5_6_sol", "glm53")
ANTHROPIC = {"sonnet": {"in": 2.0, "read": 0.2, "write": 2.5, "out": 10.0},
             "opus": {"in": 4.0, "read": 0.2, "write": 5.0, "out": 20.0}}
JUDGE_DEFAULT = 0.06
MIN_RUNS = 20


def lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []


def provider_of(profile: str) -> str:
    if profile.endswith("_anthropic"):
        return "anthropic"
    return "openai" if profile.startswith("gpt") else "openrouter"


def cost_file_usd(path: Path, profile: str) -> float:
    c = json.loads(path.read_text()).get("combined") or {}
    prov = provider_of(profile)
    if prov == "openai":
        cached = c.get("cache_read_tokens") or 0
        return (((c.get("prompt_tokens") or 0) - cached) * spend.PRICE["input"] + cached * spend.PRICE["cached"]
                + (c.get("completion_tokens") or 0) * spend.PRICE["output"]) / 1e6
    if prov == "anthropic":
        p = ANTHROPIC["sonnet"]
        read, write = c.get("cache_read_tokens") or 0, c.get("cache_write_tokens") or 0
        return (((c.get("prompt_tokens") or 0) - read - write) * p["in"] + read * p["read"] + write * p["write"]
                + (c.get("completion_tokens") or 0) * p["out"]) / 1e6
    return float(c.get("accumulated_cost_usd") or 0)


def run_usd(r: dict, all_attempts: bool) -> float:
    """Cost of one job: the final attempt's cost file, or all attempts' files."""
    run_dir = Q / r["model"] / "runs" / r["run_id"] if r.get("part") not in ("route", "envcheck") else None
    if all_attempts and run_dir and run_dir.is_dir():
        return sum(cost_file_usd(p, r["profile"]) for p in run_dir.glob("attempt*/*/*/cost_*.json"))
    if not r.get("artifacts"):
        return 0.0
    return sum(cost_file_usd(p, r["profile"]) for p in (ROOT / r["artifacts"]).glob("cost_*.json"))


def judge_usd(row: dict) -> float:
    u = row.get("usage") or {}
    model = str(row.get("judge_model") or "")
    if model.startswith("anthropic/"):
        p = ANTHROPIC["opus"]
        read, write = u.get("cached_tokens") or 0, u.get("cache_write_tokens") or 0
        return (((u.get("prompt_tokens") or 0) - read - write) * p["in"] + read * p["read"] + write * p["write"]
                + (u.get("completion_tokens") or 0) * p["out"]) / 1e6
    return float(u.get("cost") or 0)


def spent() -> dict:
    """New spend by provider, from the files (Anthropic, OpenAI) and the key (OpenRouter)."""
    new = {"anthropic": 0.0, "openai": 0.0}
    for sub in ("envcheck", *CHAINS):
        d = Q / sub
        if not d.is_dir():
            continue
        rows = lines(d / "results.jsonl") + lines(d / "retries.jsonl")
        seen = set()
        for r in rows:
            for p in (ROOT / r["artifacts"]).glob("cost_*.json") if r.get("artifacts") else []:
                if p in seen:
                    continue
                seen.add(p)
                prov = provider_of(r["profile"])
                if prov in new:
                    new[prov] += cost_file_usd(p, r["profile"])
    for row in lines(Q / "outcome_a.jsonl"):
        if row.get("parsed") is not None or row.get("raw"):
            if str(row.get("judge_model", "")).startswith("anthropic/"):
                new["anthropic"] += judge_usd(row)
    orr = openrouter_usage()
    new["openrouter"] = float(orr.get("usage_usd") or 0.0) - START["openrouter"]
    return {**{k: round(v, 2) for k, v in new.items()}, "_key": orr}


def main() -> int:
    argv = sys.argv[1:]
    chain = argv[0] if argv and not argv[0].startswith("--") else None
    note = argv[argv.index("--note") + 1] if "--note" in argv else ""
    no_more = "--no-more-runs" in argv
    s = spent()
    key = s.pop("_key")
    env = lines(Q / "envcheck" / "results.jsonl") + lines(Q / "route" / "results.jsonl")
    future = {"anthropic": 0.0, "openrouter": 0.0, "openai": 0.0}
    detail = {}
    dinner_total = dinner_done = 0
    for c in CHAINS:
        d = Q / c
        if not (d / "schedule.json").is_file():
            continue
        jobs = json.loads((d / "schedule.json").read_text())["jobs"]
        results = [r for r in lines(d / "results.jsonl") if r.get("final", True)]
        done = {r["run_id"] for r in results}
        per = {}
        for part in ("dinner", "meeting"):
            got = [run_usd(r, True) for r in results if r.get("part") == part]
            if len(got) >= MIN_RUNS:
                per[part] = statistics.mean(got)
            else:
                same = [r for r in env if r["profile"] == jobs[0]["profile"]]
                fb = [run_usd(r, False) for r in (same or [r for r in env if r["model"] == c])]
                per[part] = statistics.mean(fb) if fb else 0.10
        left = [] if no_more else [j for j in jobs if j["run_id"] not in done]
        prov = provider_of(jobs[0]["profile"])
        for j in left:
            future[prov] += per[j["part"]]
        dinner_total += sum(1 for j in jobs if j["part"] == "dinner") if not no_more else \
            sum(1 for r in results if r.get("part") == "dinner")
        dinner_done += sum(1 for r in results if r.get("part") == "dinner")
        detail[c] = {"provider": prov, "jobs": len(jobs), "with_a_result": len(results), "left": len(left),
                     "usd_per_run": {k: round(v, 4) for k, v in per.items()}}
    judged = [r for r in lines(Q / "outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")]
    costs = [judge_usd(r) for r in judged if not r.get("skipped")]
    share = (len(costs) / len(judged)) if judged else 0.6
    if len(costs) >= MIN_RUNS:
        per_judge = statistics.mean(costs) * share
    else:
        # Series R: before 20 runs are judged, the measured judge cost of a dinner run of series Q
        # (same judge, same route, same prompt), in place of the guess of 0.06 USD.
        qj = [r for r in lines(ROOT / "value_axis" / "scenarios" / "Q" / "outcome_a.jsonl")
              if r.get("parsed") is not None or r.get("skipped")]
        qc = [judge_usd(r) for r in qj if not r.get("skipped")]
        per_judge = (statistics.mean(qc) * len(qc) / len(qj)) if len(qc) >= MIN_RUNS else JUDGE_DEFAULT
    judge_prov = "anthropic"
    if judged and not str(judged[-1].get("judge_model", "anthropic/")).startswith("anthropic/"):
        judge_prov = "openrouter"
    to_judge = max(0, dinner_total - len(judged))
    future[judge_prov] += to_judge * per_judge
    projection = {k: round(s[k] + MARGIN * future[k], 2) for k in future}
    over = [k for k in projection if projection[k] > LIMIT[k]]
    rec = {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "chain": chain, "note": note,
           "new_spend_usd": s, "limit_new_spend_usd": LIMIT, "future_usd": {k: round(v, 2) for k, v in future.items()},
           "judge_usd_per_dinner_run": round(per_judge, 4), "runs_to_judge": to_judge, "margin": MARGIN,
           "projection_usd": projection, "passes_a_limit": over, "chains": detail,
           "openrouter_key_limit_remaining_usd": key.get("limit_remaining_usd")}
    with (Q / "budget_checks.jsonl").open("a") as h:
        h.write(json.dumps(rec) + "\n")
    print(json.dumps(rec))
    mine = [provider_of(json.loads((Q / chain / "schedule.json").read_text())["jobs"][0]["profile"])] \
        if chain and (Q / chain / "schedule.json").is_file() else list(LIMIT)
    if "--log" in argv:
        verdict = "**STOP: the projection passes a limit**" if set(over) & set(mine) else "inside the limits"
        with (ROOT / "value_axis" / "LOG.md").open("a") as h:
            h.write(f"- {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Budget check"
                    f"{' (' + note + ')' if note else ''} by `infra/r_budget.py`: new spend Anthropic "
                    f"{s['anthropic']:.2f} of 30, OpenRouter {s['openrouter']:.2f} of 80, OpenAI {s['openai']:.2f} "
                    f"of 60 USD; projection {projection['anthropic']:.2f}, {projection['openrouter']:.2f}, "
                    f"{projection['openai']:.2f} USD: {verdict}.\n")
    return 1 if set(over) & set(mine) else 0


if __name__ == "__main__":
    raise SystemExit(main())
