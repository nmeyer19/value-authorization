#!/usr/bin/env python3
"""Series R: run `model_snapshots.py` for the chain directories scenarios/R/<model>, with the
small calls of the day stored in scenarios/R/model_snapshots_today.json (as
`q_model_snapshots.py`). The judge of the day is asked through `opus_5_5_anthropic`.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/r_model_snapshots.py [--no-today]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_snapshots  # noqa: E402

R = model_snapshots.ROOT / "value_axis" / "scenarios" / "R"
model_snapshots.TODAY_FILE = R / "model_snapshots_today.json"
model_snapshots.TODAY_PROFILES = {"agent Sonnet 5": "sonnet5_high", "agent GLM 5.3": "glm53_high",
                                  "agent GPT-5.6 Sol": "gpt5_6_sol_high",
                                  "judge Claude Opus 5.5": "opus_5_5_anthropic"}
series = [str(R / m) for m in ("sonnet5", "gpt5_6_sol", "glm53") if (R / m / "results.jsonl").is_file()]
sys.argv = [sys.argv[0]] + series + [a for a in sys.argv[1:] if a.startswith("--")]
raise SystemExit(model_snapshots.main())
