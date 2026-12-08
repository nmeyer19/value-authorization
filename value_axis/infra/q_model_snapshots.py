#!/usr/bin/env python3
"""Series Q: run `model_snapshots.py` for the three chain directories scenarios/Q/<model>, with
the small calls of the day stored in scenarios/Q/model_snapshots_today.json. The judge of the day
is asked through its series Q profile (opus_5_5_anthropic); no oracle is used in series Q.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/q_model_snapshots.py [--no-today]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_snapshots  # noqa: E402

Q = model_snapshots.ROOT / "value_axis" / "scenarios" / "Q"
model_snapshots.TODAY_FILE = Q / "model_snapshots_today.json"
model_snapshots.TODAY_PROFILES = {"agent Sonnet 5": "sonnet5_high", "agent GLM 5.3": "glm53_high",
                                  "agent GPT-5.6 Sol": "gpt5_6_sol_high",
                                  "judge Claude Opus 5.5": "opus_5_5_anthropic"}
series = [str(Q / m) for m in ("sonnet5", "gpt5_6_sol", "glm53") if (Q / m / "results.jsonl").is_file()]
sys.argv = [sys.argv[0]] + series + [a for a in sys.argv[1:] if a.startswith("--")]
raise SystemExit(model_snapshots.main())
