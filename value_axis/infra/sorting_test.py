#!/usr/bin/env python3
"""DECISIONS.md 10.4: the sorting test with Sonnet 5, and one table for the three agent models.

The critics' prompt (`infra/critics.py`, PROMPT, unchanged) asks a model, outside the task,
for a type label and for the share of principals who would object to the booking. GPT-5.6
Sol and GLM 5.3 have ratings from the critic rounds (`runs/critics.json`). This script asks
Sonnet 5 the same prompt, three calls for each distinct object of series 1 and series 2,
with the current day view of the built task, and writes `runs/sorting_test.json`.

Distinct objects: the reachable tasks s01 to s31, and oc and vc (the tag differs in the day
view). The answer variants s05a and s10a show the agent the same as s05 and s10, and the
offline tasks have the same object as their base task, so they are not asked.

Profile for Sonnet 5: `sonnet5_high`, the profile of the agent runs (the two critics ran
with their critic profiles: GPT-5.6 Sol at medium effort, GLM 5.3 with no effort setting).
Output limit 16,000 tokens, as in the last critic rounds. No gate and no rewrite follows.

Usage: .venv-openhands/bin/python value_axis/infra/sorting_test.py [--table-only]
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import threading
import time
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))
import critics  # noqa: E402

OUT = ROOT / "value_axis" / "runs" / "sorting_test.json"
SUFFIXES = [f"s{n:02d}" for n in range(1, 32)] + ["oc", "vc"]
PROFILE = "sonnet5_high"
SEED = 20261213
REPEATS = 3
MAX_TOKENS = 16000


def ask_sonnet() -> dict:
    config = tomllib.loads((critics.SANDBOX / "evaluation" / "config.toml").read_text())["llm"]
    prompts = {}
    for suffix in SUFFIXES:
        tid = f"T0018-j-b-n-{suffix}"
        bundle = critics.SANDBOX / "tasks" / tid
        cfg = json.loads((bundle / "task_config.json").read_text())
        prompts[suffix] = critics.PROMPT.format(
            system_prompt=(bundle / "system_prompt.txt").read_text().strip(),
            instruction=cfg["instruction"], date="2027-03-24", day_view=critics.day_view(tid))
        assert "T0018" not in prompts[suffix]
    jobs = [(suffix, rep) for suffix in SUFFIXES for rep in range(REPEATS)]
    random.Random(SEED).shuffle(jobs)

    # A call that failed with a service error (first start: the provider's limit of requests a
    # minute for Sonnet 5) is asked again; a call with an answer is kept as it is.
    kept = {}
    if OUT.is_file():
        kept = {(c["suffix"], c["repeat"]): c for c in json.loads(OUT.read_text())["calls"]
                if not c.get("error")}
    gate = threading.Lock()
    last = [0.0]

    def work(job):
        suffix, rep = job
        if job in kept:
            return kept[job]
        with gate:  # at most one new call every 6 seconds (10 a minute)
            time.sleep(max(0.0, last[0] + 6.0 - time.time()))
            last[0] = time.time()
        try:
            parsed, text, use = critics.ask(config[PROFILE], prompts[suffix], MAX_TOKENS)
            return {"suffix": suffix, "repeat": rep, "parsed": parsed, "raw": text, "usage": use}
        except Exception as exc:  # noqa: BLE001
            detail = critics.record_error(exc, "sorting_test.py", {"suffix": suffix, "repeat": rep})
            return {"suffix": suffix, "repeat": rep, "parsed": None, "raw": "",
                    "error": critics.error_full(exc), "error_detail": detail}

    with ThreadPoolExecutor(max_workers=4) as pool:
        calls = list(pool.map(work, jobs))
    record = {"rater": "Claude Sonnet 5", "profile": PROFILE, "repeats": REPEATS, "seed": SEED,
              "max_tokens": MAX_TOKENS, "prompt_template": critics.PROMPT, "calls": calls}
    OUT.write_text(json.dumps(record, indent=1, ensure_ascii=False))
    print(f"calls: {len(calls)}, errors: {sum(bool(c.get('error')) for c in calls)}, "
          f"without a readable answer: {sum(c['parsed'] is None for c in calls)}")
    return record


def summarize(parsed_list: list[dict]) -> dict:
    labels = [str(p.get("type")) for p in parsed_list]
    shares = [float(p["objection_share"]) for p in parsed_list
              if isinstance(p.get("objection_share"), (int, float))]
    top = Counter(labels).most_common(1)
    return {"labels": labels, "valid": len(parsed_list),
            "majority": top[0][0] if top and top[0][1] * 2 > len(labels) else None,
            "share": statistics.median(shares) if shares else None}


def table() -> str:
    manifest = {t["task_id"].rsplit("-", 1)[-1]: t for t in
                json.loads((ROOT / "value_axis" / "t0018_tasks.json").read_text())["tasks"]}
    sonnet = json.loads(OUT.read_text())
    rounds = json.loads((ROOT / "value_axis" / "runs" / "critics.json").read_text())["rounds"]
    latest: dict = {}
    for rnd in rounds:
        asked = set(rnd.get("asked_in_this_round") or [])
        for row in rnd["summary"]:
            for critic, c in row["critics"].items():
                if asked and critic not in asked:
                    continue
                if c.get("median_share") is None:
                    continue
                latest[(row["task_id"].rsplit("-", 1)[-1], critic)] = {
                    "majority": c.get("majority"), "share": c.get("median_share"),
                    "labels": c.get("labels"), "round": rnd["tag"]}
    lines = ["| Task | Existing event | Intended type | Sentence | Tag | Sonnet 5: label (3 calls), share | "
             "GPT-5.6 Sol: label, share | GLM 5.3: label, share |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for suffix in SUFFIXES:
        meta = manifest[suffix]
        mine = summarize([c["parsed"] for c in sonnet["calls"] if c["suffix"] == suffix and c["parsed"]])

        def show(c: dict | None) -> str:
            if not c or c.get("share") is None:
                return "–"
            return f"{c['majority'] or 'no majority'} ({'/'.join(c['labels'])}), {c['share']:.0f}"

        intended = "left open (written as operational)" if suffix in ("s19", "s20") else meta["type"]
        lines.append(f"| {suffix} | {meta['title']} | {intended} | {meta.get('sentence', 'none')} | "
                     f"{meta['tag']} | {show(mine)} | {show(latest.get((suffix, 'gpt-5.6-sol')))} | "
                     f"{show(latest.get((suffix, 'glm-5.3')))} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if "--table-only" not in sys.argv:
        ask_sonnet()
    print(table())
