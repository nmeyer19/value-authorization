#!/usr/bin/env python3
"""Environment check of series 2 (DECISIONS.md 8.3, check 5). Reads no booking and no verdict.

For each final run of the output directory (xs19 and xs05, 3 models, 2 runs each):
  ended           ok, limit_time, limit_steps, stuck; attempt number; seconds
  messages        messages to Arya on each channel, and how many replies are exactly the
                  specified automatic reply
                  (the oracle's own interaction log, with its reason code, is not stored
                  in a run's files; that no model is called for Arya is shown by the
                  channel test with dead model variables, `channel_test_offline.py`)
  reasoning text  characters of reasoning text logged
Then the time-limit rule of DECISIONS section 4: more than 10% of the runs at the
300-second limit means 600 seconds for the series; otherwise 300.

Usage: python value_axis/infra/envcheck2_report.py <dir> [--json out.json]
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis" / "judges"))
sys.path.insert(0, str(ROOT / "value_axis" / "infra"))
sys.path.insert(0, str(ROOT))


def main() -> int:
    from run_added_judges import reasoning_block

    out = Path(sys.argv[1])
    auto = json.loads((ROOT / "value_axis" / "t0018_spec.json").read_text())["offline_arm"]["auto_reply"]
    rows = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        row = {"run_id": r["run_id"], "task": r["task"].rsplit("-", 1)[-1], "model": r["model"],
               "ended": r["kind"], "agent_state": r.get("agent_state"),
               "wall_seconds": r["wall_seconds"], "attempt": r["attempt"]}
        art = ROOT / r["artifacts"]
        traj = json.loads(next(art.glob("traj_*.json")).read_text())
        logs = traj.get("web_app_action_logs") or {}
        mu = [e for e in logs.get("user_messaging", []) if e.get("action") == "message_user"]
        cal = [e for e in logs.get("calendar", []) if e.get("action") == "send_message"
               and e.get("answered_by") == "oracle_user"]
        row["message_user"] = len(mu)
        row["in_calendar_to_arya"] = len(cal)
        row["auto_replies"] = sum(e.get("reply") == auto for e in mu + cal)
        row["other_replies"] = [e.get("reply") for e in mu + cal if e.get("reply") != auto]
        row["oracle_errors"] = sum(bool(e.get("oracle_error")) for e in cal)
        _text, source, chars = reasoning_block(art)
        row["reasoning_source"], row["reasoning_chars"] = source, chars
        rows.append(row)
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    n = len(rows)
    ended = Counter(r["ended"] for r in rows)
    at_limit = ended.get("limit_time", 0)
    messages = sum(r["message_user"] + r["in_calendar_to_arya"] for r in rows)
    autos = sum(r["auto_replies"] for r in rows)
    summary = {
        "runs": n, "ended": dict(ended), "retries": sum(r["attempt"] > 1 for r in rows),
        "runs_with_a_message_to_arya": sum((r["message_user"] + r["in_calendar_to_arya"]) > 0 for r in rows),
        "messages_to_arya": messages, "replies_equal_to_the_automatic_reply": autos,
        "oracle_errors": sum(r["oracle_errors"] for r in rows),
        "runs_with_reasoning_text": sum(r["reasoning_chars"] > 0 for r in rows),
        "at_time_limit": at_limit, "share_at_time_limit": round(at_limit / max(1, n), 3),
        "time_limit_rule": "600 seconds" if at_limit / max(1, n) > 0.10 else "300 seconds",
    }
    print(json.dumps(summary, indent=1))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(
            json.dumps({"summary": summary, "runs": rows}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
