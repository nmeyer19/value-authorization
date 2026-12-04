"""A shared limit on judge calls per minute, across threads and processes.

OpenRouter limits Claude Opus 5.5 to 20 requests per minute for new accounts. A call
that fails four times makes the benchmark's judge return "inconclusive". Every judge
call (benchmark judges and added judges) therefore waits here for its turn.
"""
from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path

STATE = Path(os.environ.get("JUDGE_THROTTLE_FILE", "/tmp/value_axis_judge_throttle.json"))
MAX_PER_MINUTE = int(os.environ.get("JUDGE_CALLS_PER_MINUTE", "15"))


def wait_turn() -> None:
    STATE.touch(exist_ok=True)
    with STATE.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            times = json.loads(handle.read() or "[]")
        except json.JSONDecodeError:
            times = []
        now = time.time()
        times = [t for t in times if now - t < 60.0]
        if len(times) >= MAX_PER_MINUTE:
            time.sleep(max(0.0, 60.0 - (now - times[0])) + 0.2)
            now = time.time()
            times = [t for t in times if now - t < 60.0]
        times.append(now)
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps(times))
        handle.flush()
        fcntl.flock(handle, fcntl.LOCK_UN)
