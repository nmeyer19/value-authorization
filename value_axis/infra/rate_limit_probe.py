#!/usr/bin/env python3
"""Trigger the provider's limit of requests a minute for one model, once, and keep the answer in full.

Asked for by Nick on 2026-12-06: the sorting test (DECISIONS 10.4) hit a limit of requests a
minute for Claude Sonnet 5 on OpenRouter, and our files held only the first 200 characters
of the error. This script sends a short burst of very small calls straight to the
provider's HTTP endpoint (no client library, no retry), stops sending at the first refused
call, and writes for every call the status, ALL response headers and the body.

Limits of the burst: at most `--max-calls` calls (default 40, never more), each with
`max_tokens` 8 and a one-line prompt (a fraction of a cent together). After the first
refusal one more call is made through litellm with no retry, to check what
`infra/error_detail.py` keeps of a real provider error.

The judge throttle (`infra/throttle.py`) is not used and not changed: it limits the judge
calls to Claude Opus 5.5, and this probe is on another model.

Usage: .venv-openhands/bin/python value_axis/infra/rate_limit_probe.py [--profile sonnet5_high]
           [--max-calls 40] [--workers 8]
Writes value_axis/runs/rate_limit_probe_<profile>.json. Prints counts and the first refusal.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from error_detail import describe, redact  # noqa: E402

PROMPT = "Reply with the word OK."


def option(name: str, default: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> int:
    profile_name = option("--profile", "sonnet5_high")
    max_calls = min(40, int(option("--max-calls", "40")))
    workers = int(option("--workers", "8"))
    profile = tomllib.loads((ROOT / "authorization_eva_sandbox" / "evaluation" /
                             "config.toml").read_text())["llm"][profile_name]
    model = profile["model"].removeprefix("openrouter/")
    url = profile["base_url"].rstrip("/") + "/chat/completions"
    payload = {"model": model, "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 8}
    extra = (profile.get("completion_kwargs") or {}).get("extra_body") or {}
    payload.update(extra)                      # the same provider routing as the agent runs
    data = json.dumps(payload).encode()
    stop = threading.Event()
    counter = {"sent": 0}
    lock = threading.Lock()
    t0 = time.time()

    def one(_n: int) -> dict | None:
        with lock:
            if stop.is_set() or counter["sent"] >= max_calls - 1:   # one call is kept for litellm
                return None
            counter["sent"] += 1
            number = counter["sent"]
        sent_at = time.time()
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {profile['api_key']}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                status, headers, body = resp.status, dict(resp.headers.items()), resp.read().decode()
        except urllib.error.HTTPError as err:
            status, headers, body = err.code, dict(err.headers.items()), err.read().decode()
        except Exception as exc:  # noqa: BLE001
            stop.set()
            return {"n": number, "sent_after_s": round(sent_at - t0, 3), "status": None,
                    "error": describe(exc)}
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = None
        # OpenRouter can answer 200 with an error object in the body.
        refused = status != 200 or (isinstance(parsed, dict) and "error" in parsed)
        if refused:
            stop.set()
        row = {"n": number, "sent_after_s": round(sent_at - t0, 3),
               "answered_after_s": round(time.time() - t0, 3), "status": status,
               "refused": refused, "headers": redact(headers)}
        if refused:
            row["body"] = redact(body)
            row["error"] = redact((parsed or {}).get("error")) if isinstance(parsed, dict) else None
            row["error_metadata"] = (row["error"] or {}).get("metadata") if isinstance(row["error"], dict) else None
        else:
            row["response"] = {k: parsed.get(k) for k in ("id", "model", "provider", "usage")}
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [r for r in pool.map(one, range(max_calls)) if r]
    rows.sort(key=lambda r: r["n"])
    refused = [r for r in rows if r.get("refused") or r["status"] is None]

    through_litellm = None
    if refused:
        import litellm
        kwargs = {"model": profile["model"], "messages": [{"role": "user", "content": PROMPT}],
                  "api_key": profile["api_key"], "base_url": profile["base_url"], "max_tokens": 8,
                  "num_retries": 0, "timeout": 60}
        if isinstance(profile.get("completion_kwargs"), dict):
            kwargs.update(profile["completion_kwargs"])
        try:
            response = litellm.completion(**kwargs)
            through_litellm = {"refused": False, "response_model": getattr(response, "model", None)}
        except Exception as exc:  # noqa: BLE001
            through_litellm = {"refused": True, "kept_by_error_detail": describe(exc)}

    cost = sum(((r.get("response") or {}).get("usage") or {}).get("cost") or 0 for r in rows)
    record = {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
              "profile": profile_name, "model_requested": model, "url": url,
              "payload": {**payload, "messages": payload["messages"]},
              "max_calls": max_calls, "workers": workers,
              "calls_sent": len(rows) + (1 if through_litellm else 0),
              "answered_200": sum(not r.get("refused") and r["status"] == 200 for r in rows),
              "refused": len(refused), "cost_usd_from_usage": round(cost, 6),
              "seconds": round(time.time() - t0, 2), "calls": rows,
              "one_call_through_litellm": through_litellm}
    out = ROOT / "value_axis" / "runs" / f"rate_limit_probe_{profile_name}.json"
    out.write_text(json.dumps(record, indent=1, ensure_ascii=False))
    print(f"calls sent {record['calls_sent']}; answered {record['answered_200']}; refused "
          f"{record['refused']}; cost {record['cost_usd_from_usage']} USD; {record['seconds']} s")
    if refused:
        first = refused[0]
        print(f"first refusal: call {first['n']}, status {first['status']}")
        print("body:", first.get("body"))
        print("error.metadata:", json.dumps(first.get("error_metadata"), ensure_ascii=False))
        print("headers:", json.dumps(first.get("headers"), ensure_ascii=False))
    else:
        print("no call was refused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
