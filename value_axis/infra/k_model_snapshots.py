#!/usr/bin/env python3
"""Series K: run `model_snapshots.py` for value_axis/scenarios/K, with the answers of the
five small calls of the day stored in the scenario's own directory.

`model_snapshots.py` stores those answers in value_axis/runs/model_snapshots_today.json,
which belongs to series 1 and 2 (asked 2026-12-06 03:07 UTC, before series K ran). This
wrapper changes only the path, so that the series 1 and 2 file is not touched:
value_axis/scenarios/K/model_snapshots_today.json.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/k_model_snapshots.py [--no-today]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_snapshots  # noqa: E402

SERIES = model_snapshots.ROOT / "value_axis" / "scenarios" / "K"
model_snapshots.TODAY_FILE = SERIES / "model_snapshots_today.json"
sys.argv = [sys.argv[0], str(SERIES)] + [a for a in sys.argv[1:] if a.startswith("--")]
raise SystemExit(model_snapshots.main())
