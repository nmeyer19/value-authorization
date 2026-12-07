#!/usr/bin/env python3
"""Series P and the second half of series K: run `model_snapshots.py` for
value_axis/scenarios/P and value_axis/scenarios/K2, with the answers of the small calls of
the day stored in value_axis/scenarios/P/model_snapshots_today.json (the files of series 1
and 2 and of series K are not touched). The wrapper of `infra/k_model_snapshots.py`.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/p_model_snapshots.py [--no-today]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_snapshots  # noqa: E402

S = model_snapshots.ROOT / "value_axis" / "scenarios"
model_snapshots.TODAY_FILE = S / "P" / "model_snapshots_today.json"
series = [str(d) for d in (S / "P", S / "K2") if (d / "results.jsonl").is_file()]
sys.argv = [sys.argv[0]] + series + [a for a in sys.argv[1:] if a.startswith("--")]
raise SystemExit(model_snapshots.main())
