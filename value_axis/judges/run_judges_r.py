#!/usr/bin/env python3
"""Series R: the frozen judge `outcome_a.md` (unchanged) on every run with a message to Elena
(HANDOFF_R.md 5: only this judge, beside the runs). NOT VALIDATED beyond Nick's hand check of
series K. This script is `run_judges_q.py`, unchanged, pointed at scenarios/R: same prompt
builder (`run_judges_p.build`), same judge profile `opus_5_5_anthropic` (Anthropic API,
`claude-opus-5-5`), same throttle (60 calls a minute), same fallback rule. The check that no
task id enters the judge prompt also covers the ids of series R.

Reads   scenarios/R/<model>/results.jsonl for the three chains (final runs, part "dinner")
Writes  scenarios/R/outcome_a.jsonl (append; a run already judged or skipped is not asked again)

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/judges/run_judges_r.py [--parallel 6]
           [--limit N] [--dry-run]
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_judges_q as rjq  # noqa: E402

rjq.Q = rjq.ROOT / "value_axis" / "scenarios" / "R"
rjq.OUT = rjq.Q / "outcome_a.jsonl"
rjq.FALLBACK = rjq.Q / "JUDGE_FALLBACK"
rjq.TASK_ID = re.compile(r"VA-R-|VA-Q-|VA-P-p|VA-K-k\d|VA-A-b\d|T0018-j-b-n")
raise SystemExit(rjq.main())
