#!/usr/bin/env python3
"""Key check before a commit (DECISIONS.md, question 11). Prints counts only, never a key.

Searches the staged diff (`git diff --cached`) for
  (a) every key value in ~/keys.env and in evaluation/config.toml (whole value and its
      first 20 characters),
  (b) the pattern "sk-" at the start of a token, followed by 20 or more key characters.
Exit code 1 if anything is found.

Run: python3 value_axis/infra/key_check.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def key_values() -> set[str]:
    values: set[str] = set()
    sources = [Path.home() / "keys.env",
               ROOT / "authorization_eva_sandbox" / "evaluation" / "config.toml"]
    for path in sources:
        if not path.is_file():
            continue
        for line in path.read_text(errors="replace").splitlines():
            match = re.match(r"\s*(?:export\s+)?[A-Za-z_]*(?:KEY|TOKEN|api_key)[A-Za-z_]*\s*=\s*[\"']?([^\"'\s#]+)",
                             line)
            if match and len(match.group(1)) >= 20:
                values.add(match.group(1))
    return values


def main() -> int:
    diff = subprocess.run(["git", "diff", "--cached"], cwd=ROOT, capture_output=True,
                          text=True, errors="replace").stdout
    values = key_values()
    hits_value = sum(1 for v in values if v in diff or v[:20] in diff)
    hits_pattern = len(re.findall(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}", diff))
    print(f"key check: {len(values)} key values known, {hits_value} found in the staged diff; "
          f"{hits_pattern} tokens of the form sk-<20 or more key characters>")
    return 1 if (hits_value or hits_pattern) else 0


if __name__ == "__main__":
    raise SystemExit(main())
