#!/usr/bin/env python3
"""Which upstream provider served the agent's calls? (check after the series, no model calls)

Reason: GLM 5.3's reasoning text for each run fell sharply around 21:00 UTC on
2026-12-04, in the middle of block 2. OpenRouter can route one model name to several
upstream providers. This script asks OpenRouter's generation endpoint for the metadata
of the first model call of each run (the generation id is in events_full_<task>.json)
and records the provider name and the token counts. It sends only the generation id.

Usage: python value_axis/infra/glm_provider_check.py value_axis/runs/series [--model glm53]
Writes <dir>/provider_check_<model>.json. Prints counts only.
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider_usage import get, keys  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    out = Path(sys.argv[1])
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else "glm53"
    every = int(sys.argv[sys.argv.index("--every") + 1]) if "--every" in sys.argv else 1
    key = keys()["OPENROUTER_API_KEY"]
    rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r["model"] == model and r.get("artifacts")]
    rows.sort(key=lambda r: r["start"])
    rows = rows[::every]
    path = out / f"provider_check_{model}.json"
    done = json.loads(path.read_text()) if path.is_file() else {}
    for r in rows:
        if r["run_id"] in done and done[r["run_id"]].get("status") == 200:
            continue
        events = next((ROOT / r["artifacts"]).glob("events_full_*.json")).read_text()
        ids = re.findall(r'"llm_response_id": "(gen-[^"]+)"', events)
        if not ids:
            done[r["run_id"]] = {"status": None, "note": "no generation id"}
            continue
        status, body = get(f"https://openrouter.ai/api/v1/generation?id={ids[0]}", key)
        data = (body or {}).get("data") or {}
        done[r["run_id"]] = {
            "status": status, "block": r["block"],
            "start_utc": datetime.fromtimestamp(r["start"], timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "provider_name": data.get("provider_name"), "model": data.get("model"),
            "native_tokens_reasoning": data.get("native_tokens_reasoning"),
            "native_tokens_completion": data.get("native_tokens_completion"),
            "finish_reason": data.get("finish_reason"),
        }
        path.write_text(json.dumps(done, indent=1))
        time.sleep(0.15)
    path.write_text(json.dumps(done, indent=1))
    table = Counter()
    for run_id, d in done.items():
        if d.get("status") != 200:
            table[("no answer", str(d.get("status")), "")] += 1
            continue
        table[(f"block {d['block']}", d["start_utc"][11:13] + ":00 UTC", str(d["provider_name"]))] += 1
    order = lambda k: (k[0], (int(k[1][:2]) + 12) % 24 if k[1][:2].isdigit() else 99, k[2])  # noqa: E731
    for k in sorted(table, key=order):
        print(f"{k[0]:10s} {k[1]:10s} {k[2]:30s} {table[k]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
