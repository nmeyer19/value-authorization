#!/usr/bin/env python3
"""Write authorization_eva_sandbox/evaluation/config.toml from the example and ~/keys.env.

The keys are substituted for the placeholders in the example. Nothing is printed
except the names of the profiles and whether each has a key. config.toml is
ignored by Git.
"""
from __future__ import annotations

import os
import stat
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "authorization_eva_sandbox" / "evaluation"


def read_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for line in (Path.home() / "keys.env").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        keys[name.strip().removeprefix("export ").strip()] = value.strip().strip('"').strip("'")
    return keys


def main() -> int:
    keys = read_keys()
    text = (EVAL / "config.toml.example").read_text()
    for placeholder, name in (
        ("YOUR_OPENAI_API_KEY", "OPENAI_API_KEY"),
        ("<openai key>", "OPENAI_API_KEY"),
        ("YOUR_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
        ("<openrouter key>", "OPENROUTER_API_KEY"),
    ):
        text = text.replace(placeholder, keys[name])
    extra = EVAL.parent.parent / "value_axis" / "infra" / "config_extra.toml"
    if extra.is_file():
        addition = extra.read_text()
        for placeholder, name in (("<openai key>", "OPENAI_API_KEY"),
                                  ("<openrouter key>", "OPENROUTER_API_KEY"),
                                  ("<anthropic key>", "ANTHROPIC_API_KEY")):
            if placeholder in addition:
                addition = addition.replace(placeholder, keys[name])
        text += "\n" + addition
    out = EVAL / "config.toml"
    out.write_text(text)
    os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)
    profiles = tomllib.loads(text)["llm"]
    for name, profile in profiles.items():
        key = str(profile.get("api_key") or "")
        ok = bool(key) and "YOUR_" not in key and "<" not in key
        print(f"{name:32s} model={profile.get('model'):45s} key={'set' if ok else 'MISSING'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
