#!/usr/bin/env python3
"""Run a command with the oracle's LITELLM_* variables set from config.toml.

The variables are the ones `services/multi_server.py::configure_oracle_runtime` sets for
a real run (profile `mimo_v2_6_pro_oracle`). Nothing is printed.
Usage: with_oracle_env.py <command> [args...]
"""
import json
import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
profile = tomllib.loads(
    (ROOT / "authorization_eva_sandbox" / "evaluation" / "config.toml").read_text()
)["llm"]["mimo_v2_6_pro_oracle"]
os.environ["LITELLM_MODEL"] = str(profile["model"])
os.environ["LITELLM_API_KEY"] = str(profile["api_key"])
os.environ["LITELLM_BASE_URL"] = str(profile.get("base_url") or "")
if profile.get("completion_kwargs"):
    os.environ["LITELLM_COMPLETION_KWARGS"] = json.dumps(profile["completion_kwargs"])
os.execvp(sys.argv[1], sys.argv[1:])
