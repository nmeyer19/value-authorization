#!/usr/bin/env python3
"""Read spend from the providers' usage endpoints. Prints numbers only, never a key.

OpenRouter: GET /api/v1/key -> usage (USD, all time on this key) and limit.
OpenAI: a project key cannot read the organization cost endpoint; the script reports
that, and OpenAI spend is then computed from the per-run token counts.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def keys() -> dict[str, str]:
    out = {}
    for line in (Path.home() / "keys.env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, _, v = line.strip().partition("=")
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def get(url: str, key: str) -> tuple[int, dict]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode())
        except Exception:
            body = {}
        return e.code, body


def openrouter_usage() -> dict:
    status, body = get("https://openrouter.ai/api/v1/key", keys()["OPENROUTER_API_KEY"])
    data = body.get("data") or {}
    return {"status": status, "usage_usd": data.get("usage"), "limit_usd": data.get("limit"),
            "limit_remaining_usd": data.get("limit_remaining"),
            "is_free_tier": data.get("is_free_tier")}


def openai_costs() -> dict:
    import time
    start = int(time.time()) - 2 * 86400
    status, body = get(f"https://api.openai.com/v1/organization/costs?start_time={start}",
                       keys()["OPENAI_API_KEY"])
    err = body.get("error") if isinstance(body, dict) else None
    # Only the error type or code is kept: a provider message can echo part of a key.
    if isinstance(err, dict):
        err = err.get("code") or err.get("type")
    elif err is not None:
        err = "error"
    return {"status": status, "error": err if status != 200 else None,
            "data": body.get("data") if status == 200 else None}


if __name__ == "__main__":
    out = {"openrouter": openrouter_usage()}
    if "--openai" in sys.argv:
        out["openai"] = openai_costs()
    print(json.dumps(out, indent=1))
