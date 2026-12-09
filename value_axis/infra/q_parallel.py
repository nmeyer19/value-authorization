#!/usr/bin/env python3
"""Series Q: the number of parallel runs of one model's chain before its next block, by the
rule of HANDOFF_Q.md 5.4 (a decision by rule, never by an outcome). Prints the number.

Rule (evaluated at block boundaries; a block is 74 or 51 runs):
  start           6; Sonnet 5 4 and GLM 5.3 3 (LOG 2026-12-08: OpenRouter's limit of 20
                  requests a minute and the container cap).
  step up to 6    (a chain that started lower) when it has 60 or more finished runs at its
                  number, with the test below.
  every step up   also needs no run at the time limit since the last step (rate waits inside a
                  run may not reach run.log: the SDK retries inside the agent container).
  step up to 10   when the chain has 60 or more finished runs at 6, and among all its runs
                  so far: no refusal for rate, no infrastructure failure, and the host memory
                  peak under 70%.
  step up to 14   when the chain has 100 or more finished runs at 10, with the same test on
                  those runs, and the provider has room: no refusal for rate in any run of
                  the chain so far. (GLM 5.3 is under OpenRouter's limit of 20 requests a
                  minute: a refusal for rate ends its steps up.)
  step down by 4  when the last block has more than 3% of its runs with an infrastructure
                  failure (a retried attempt or a final `infra` result). Never below 2.
  container cap   the sum of the parallel runs of the three chains never passes the cap of
                  `scenarios/Q/container_cap.json` (set from measured memory, host memory
                  under 70%); a chain that would pass it waits at its present number.

"Infrastructure failure" counts every retried attempt (`retries.jsonl`) and every final
result of kind `infra`. "Refusal for rate": a run whose `run.log` or final `last_error`
matches /RateLimitError|rate limit exceeded|Too Many Requests|error code: 429/i.
Memory: `memory_peak.json` of run_batch.py (host used MB, sampled every 10 s), as a share
of MemTotal. Every decision is appended to <chain dir>/parallel_steps.jsonl with its time.

Usage: python value_axis/infra/q_parallel.py <chain dir> <next block>
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
Q = ROOT / "value_axis" / "scenarios" / "Q"
RATE = re.compile(r"RateLimitError|rate limit exceeded|Too Many Requests|error code: 429", re.I)
CHAINS = ("sonnet5", "gpt5_6_sol", "glm53")


def lines(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []


def mem_total_mb() -> float:
    for ln in Path("/proc/meminfo").read_text().splitlines():
        if ln.startswith("MemTotal"):
            return int(ln.split()[1]) / 1024
    return 16000.0


def rate_refused(r: dict) -> bool:
    if RATE.search(str(r.get("last_error") or "")):
        return True
    art = r.get("artifacts")
    run_dir = Q / r["model"] / "runs" / r["run_id"]
    for log in run_dir.glob("attempt*/run.log"):
        try:
            if RATE.search(log.read_text(errors="replace")):
                return True
        except OSError:
            pass
    return False


def current(d: Path) -> int:
    steps = lines(d / "parallel_steps.jsonl")
    return steps[-1]["parallel"] if steps else 6


def main() -> int:
    d, block = Path(sys.argv[1]).resolve(), int(sys.argv[2])
    steps = lines(d / "parallel_steps.jsonl")
    results = [r for r in lines(d / "results.jsonl") if r.get("final", True)]
    retries = lines(d / "retries.jsonl")
    now_p = steps[-1]["parallel"] if steps else 6
    since = steps[-1]["runs_at_step"] if steps else 0       # runs of the chain when the present number began
    peak = json.loads((d / "memory_peak.json").read_text()) if (d / "memory_peak.json").is_file() else {}
    mem_share = (peak.get("host_used_mb") or 0) / mem_total_mb()
    rate_runs = sorted(r["run_id"] for r in results if rate_refused(r))
    infra_runs = sorted({r["run_id"] for r in retries} | {r["run_id"] for r in results if r["kind"] == "infra"})
    last_block = max((r["block"] for r in results), default=None)
    reason, new_p = "no change", now_p
    if last_block is not None:
        in_last = [r for r in results if r["block"] == last_block]
        bad_last = {r["run_id"] for r in retries if r.get("block") == last_block} | \
                   {r["run_id"] for r in in_last if r["kind"] == "infra"}
        if in_last and len(bad_last) / len(in_last) > 0.03:
            new_p, reason = max(2, now_p - 4), (f"step down: block {last_block} has {len(bad_last)} of "
                                                f"{len(in_last)} runs with an infrastructure failure (> 3%)")
    if new_p == now_p:
        n_at_p = len(results) - since
        at_limit = [r["run_id"] for r in results[since:] if r["kind"] == "limit_time"]
        # refusals and failures count only since the last step (the whole history would hold a chain down for good)
        since_ids = {r["run_id"] for r in results[since:]}
        since_blocks = {r["block"] for r in results[since:]}
        rate_runs = [x for x in rate_runs if x in since_ids]
        infra_runs = sorted({r["run_id"] for r in retries if r.get("block") in since_blocks}
                            | {r["run_id"] for r in results[since:] if r["kind"] == "infra"})
        clean = not rate_runs and not infra_runs and mem_share < 0.70 and not at_limit
        if now_p < 6 and n_at_p >= 60 and clean:
            new_p, reason = 6, (f"step up to the handoff's start value: {n_at_p} runs at {now_p}, no refusal for rate, "
                                f"no run at the time limit, no infrastructure failure, memory peak {mem_share:.0%}")
        elif now_p == 6 and n_at_p >= 60 and clean:
            new_p, reason = 10, f"step up: {n_at_p} runs at 6, no refusal for rate, no infrastructure failure, memory peak {mem_share:.0%}"
        elif now_p == 10 and n_at_p >= 100 and clean:
            new_p, reason = 14, f"step up: {n_at_p} runs at 10, no refusal for rate (provider has room), no infrastructure failure, memory peak {mem_share:.0%}"
        elif now_p <= 10 and not clean:
            reason = (f"no step up: refusals for rate {len(rate_runs)}, infrastructure failures {len(infra_runs)}, "
                      f"runs at the time limit since the last step {len(at_limit)}, memory peak {mem_share:.0%}")
    cap = json.loads((Q / "container_cap.json").read_text())["cap"] if (Q / "container_cap.json").is_file() else 30
    others = sum(current(Q / c) for c in CHAINS if (Q / c) != d and (Q / c / "CHAIN_STATE").is_file()
                 and not (Q / c / "CHAIN_DONE").is_file())
    if new_p > now_p and others + new_p > cap:
        reason += f"; held at {now_p}: the other chains run {others}, the cap is {cap}"
        new_p = now_p
    if others + new_p > cap:                                  # the cap was lowered: fit under it
        reason = f"step down to fit the cap: the other chains run {others}, the cap is {cap}"
        new_p = max(1, cap - others)
    if new_p != now_p or not steps:
        rec = {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "before_block": block,
               "parallel": new_p, "previous": now_p if steps else None, "runs_at_step": len(results),
               "reason": reason if steps else "start at 6 (handoff 5.4)", "rate_refused_runs": rate_runs[:20],
               "infra_failure_runs": infra_runs[:20], "memory_peak_share": round(mem_share, 3), "cap": cap}
        with (d / "parallel_steps.jsonl").open("a") as h:
            h.write(json.dumps(rec) + "\n")
    print(new_p)
    print(reason, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
