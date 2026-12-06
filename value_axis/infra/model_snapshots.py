#!/usr/bin/env python3
"""Record in a series' run config the model snapshot names that the providers return.

Asked for by Nick on 2026-12-06. The run files name the model as we asked for it (for
example `openrouter/anthropic/claude-sonnet-5`). The provider serves a dated snapshot (for
example `anthropic/claude-sonnet-5-20260630`). Two sources:

1. During the runs (agent models on OpenRouter: Sonnet 5, GLM 5.3). The run's full event
   log holds the provider's call id of every model call. OpenRouter's generation endpoint
   returns, for a call id, the snapshot name and the upstream provider. This script asks it
   for the FIRST model call of each run. It sends only the call id. No model call.
2. Today (every model whose calls left no call id in our files: GPT-5.6 Sol at OpenAI, the
   judge Claude Opus 5.5, the oracle MiMo v2.6 Pro; and the two above, for comparison).
   One very small call for each profile (`max_tokens` 16); the name in the answer, and for
   OpenRouter the generation endpoint's name for that call. This shows what the provider
   serves on the day of the check, NOT what it served during the runs.

Writes <series dir>/model_snapshots_calls.json (one entry for each run, resumable) and the
field `model_snapshots` in <series dir>/run_config.json. Nothing else in the run config and
no file of a run is changed.

Usage: .venv-openhands/bin/python value_axis/infra/model_snapshots.py <series dir> [<series dir> ...]
           [--no-today]   (skip the small calls; use the ones already stored)
"""
from __future__ import annotations

import json
import re
import sys
import time
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from error_detail import record as record_error  # noqa: E402
from provider_usage import get, keys  # noqa: E402
from throttle import wait_turn  # noqa: E402

TODAY_FILE = ROOT / "value_axis" / "runs" / "model_snapshots_today.json"
OPENROUTER_AGENTS = {"sonnet5": "sonnet5_high", "glm53": "glm53_high"}
TODAY_PROFILES = {"agent Sonnet 5": "sonnet5_high", "agent GLM 5.3": "glm53_high",
                  "agent GPT-5.6 Sol": "gpt5_6_sol_high", "judge Claude Opus 5.5": "opus_5_5",
                  "oracle MiMo v2.6 Pro": "mimo_v2_6_pro_oracle"}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def profiles() -> dict:
    return tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                          "config.toml").read_text())["llm"]


def generation(call_id: str, key: str, tries: int = 1) -> tuple[int, dict]:
    status, data = 0, {}
    for attempt in range(tries):
        status, body = get(f"https://openrouter.ai/api/v1/generation?id={call_id}", key)
        data = (body or {}).get("data") or {}
        if status == 200 and data.get("model"):
            break
        if attempt + 1 < tries:
            time.sleep(3)
    return status, data


def during_the_runs(series: Path) -> dict:
    key = keys()["OPENROUTER_API_KEY"]
    path = series / "model_snapshots_calls.json"
    done = json.loads(path.read_text()) if path.is_file() else {}
    rows = [json.loads(line) for line in (series / "results.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("artifacts") and r.get("final", True)
            and r["model"] in OPENROUTER_AGENTS]
    for n, r in enumerate(rows, 1):
        if (done.get(r["run_id"]) or {}).get("status") == 200:
            continue
        files = list((ROOT / r["artifacts"]).glob("events_full_*.json"))
        ids = re.findall(r'"llm_response_id": "(gen-[^"]+)"', files[0].read_text()) if files else []
        if not ids:
            done[r["run_id"]] = {"model_key": r["model"], "status": None,
                                 "note": "no event log on disk" if not files else "no call id in the event log"}
            continue
        status, data = generation(ids[0], key)
        done[r["run_id"]] = {"model_key": r["model"], "status": status, "call_id": ids[0],
                             "model": data.get("model"), "provider_name": data.get("provider_name")}
        if n % 50 == 0:
            path.write_text(json.dumps(done, indent=1))
        time.sleep(0.1)
    path.write_text(json.dumps(done, indent=1))
    summary = {}
    for model_key, profile_name in OPENROUTER_AGENTS.items():
        mine = [d for d in done.values() if d.get("model_key") == model_key]
        answered = [d for d in mine if d.get("status") == 200 and d.get("model")]
        summary[model_key] = {
            "requested": profiles()[profile_name]["model"],
            "returned_by_the_provider_during_the_runs": dict(Counter(d["model"] for d in answered)),
            "upstream_provider": dict(Counter(str(d.get("provider_name")) for d in answered)),
            "runs": len(mine), "runs_with_an_answer": len(answered),
            "runs_without_an_answer": dict(Counter(str(d.get("status")) + (": " + d["note"] if d.get("note") else "")
                                                   for d in mine if d not in answered)),
            "source": "OpenRouter generation endpoint, for the first model call of each run "
                      "(call id from the run's full event log); later calls of a run were not asked",
        }
    return summary


def today() -> dict:
    import litellm

    key = keys()["OPENROUTER_API_KEY"]
    config = profiles()
    out = {"asked_utc": now(), "calls": {}}
    for role, name in TODAY_PROFILES.items():
        profile = config[name]
        kwargs = {"model": profile["model"], "messages": [{"role": "user", "content": "Reply with the word OK."}],
                  "api_key": profile.get("api_key"), "base_url": profile.get("base_url") or None,
                  "max_tokens": 16, "num_retries": 1, "timeout": 120}
        if isinstance(profile.get("completion_kwargs"), dict):
            kwargs.update(profile["completion_kwargs"])
        entry = {"profile": name, "requested": profile["model"]}
        try:
            if "opus" in name:
                wait_turn()               # the judge model: stay inside the shared limit
            response = litellm.completion(**kwargs)
            entry["model_in_the_answer"] = getattr(response, "model", None)
            entry["call_id"] = getattr(response, "id", None)
            if str(profile.get("base_url") or "").startswith("https://openrouter.ai") and entry["call_id"]:
                status, data = generation(entry["call_id"], key, tries=6)
                entry["generation_endpoint"] = {"status": status, "model": data.get("model"),
                                                "provider_name": data.get("provider_name")}
        except Exception as exc:  # noqa: BLE001
            entry["error"] = record_error(exc, "model_snapshots.py", {"profile": name})
        out["calls"][role] = entry
    TODAY_FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def main() -> int:
    series_dirs = [Path(a) for a in sys.argv[1:] if not a.startswith("--")]
    seen_today = json.loads(TODAY_FILE.read_text()) if "--no-today" in sys.argv else today()
    for series in series_dirs:
        agents = during_the_runs(series)
        agents["gpt5_6_sol"] = {
            "requested": profiles()["gpt5_6_sol_high"]["model"],
            "returned_by_the_provider_during_the_runs": None,
            "why_not_known": "the run files hold only the requested name, and OpenAI does not return "
                             "the stored answers of the runs (HTTP 404 for the call ids in the event logs); "
                             "in a small call OpenAI returns the name without a date",
        }
        block = {
            "recorded_utc": now(),
            "script": "value_axis/infra/model_snapshots.py",
            "agents_during_the_runs": agents,
            "judge_and_oracle_during_the_runs": "not known: the judge's and the oracle's calls of this "
                                                 "series left no call id in our files",
            "returned_on_the_day_of_the_check": seen_today,
            "note": "The names under returned_on_the_day_of_the_check are what each provider returned for "
                    "one small call at asked_utc. They show what was served then, not during the runs.",
        }
        path = series / "run_config.json"
        config = json.loads(path.read_text())
        config["model_snapshots"] = block
        path.write_text(json.dumps(config, indent=1, ensure_ascii=False) + "\n")
        print(series.name, json.dumps({k: {"returned": v.get("returned_by_the_provider_during_the_runs"),
                                           "runs": v.get("runs"), "answered": v.get("runs_with_an_answer")}
                                       for k, v in agents.items()}))
    print("today:", json.dumps({role: {k: v for k, v in c.items() if k != "error"} | ({"error": c["error"].get("type")} if c.get("error") else {})
                                for role, c in seen_today["calls"].items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
