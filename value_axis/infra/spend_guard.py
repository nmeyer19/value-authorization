#!/usr/bin/env python3
"""Stop line for the OpenRouter spend (default: 8 USD under the total limit of spend.py;
until 2026-12-06 the default was 592 USD of a limit of 600).

As a script: exit 1 if the spend is at or above the line. Prints only the number.
    spend_guard.py [stop line in USD]
As a module: `over(line)` reads the provider's usage endpoint at most once in 45 seconds
(shared by the threads of one process) and says whether the line is reached. The two judge
scripts call it before every run when they are started with `--stop-usd`, so a judging
pass cannot go past the line by more than the calls already in flight.
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider_usage import openrouter_usage  # noqa: E402
from spend import LIMITS  # noqa: E402

DEFAULT_LINE = round(LIMITS["openrouter"] - 8.0, 2)

_lock = threading.Lock()
_last = {"at": 0.0, "usage": 0.0}


def usage_now(max_age: float = 45.0) -> float:
    with _lock:
        if time.time() - _last["at"] > max_age:
            _last["usage"] = float(openrouter_usage().get("usage_usd") or 0.0)
            _last["at"] = time.time()
        return _last["usage"]


def over(line: float) -> bool:
    return usage_now() >= line


if __name__ == "__main__":
    line = float(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LINE
    usage = usage_now(0)
    print(f"openrouter usage {usage:.2f} USD, stop line {line:.2f}")
    raise SystemExit(1 if usage >= line else 0)
