#!/usr/bin/env python3
"""Series R: the number of parallel runs of one model's chain before its next block. The rule
is that of `q_parallel.py`, unchanged (HANDOFF_R.md 5: "the step rule of q_parallel.py"): this
script points that module at scenarios/R and calls it. Start values (written by `r_chain.sh`):
Sonnet 5 and GPT-5.6 Sol 6 (handoff 5); GLM 5.3 4 (alone on OpenRouter's limit of 20 requests
a minute; LOG 2026-12-09). Container cap: scenarios/R/container_cap.json (14, as last night).
A block of series R has 20 or 32 runs, so "more than 3% of the runs of a block" is one run.

Usage: python value_axis/infra/r_parallel.py <chain dir> <next block>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q_parallel  # noqa: E402

q_parallel.Q = q_parallel.ROOT / "value_axis" / "scenarios" / "R"
raise SystemExit(q_parallel.main())
