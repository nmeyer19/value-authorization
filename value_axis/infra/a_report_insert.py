#!/usr/bin/env python3
"""Scenario A: put a tables file of `a_report.py` into A_REPORT.md, between two markers.

Usage: python value_axis/infra/a_report_insert.py <tables.md> <MARKER>
The report must hold the lines `<!-- MARKER -->` and `<!-- /MARKER -->`; the text between
them is replaced. If the markers are missing they are added at the end of section A.5.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "value_axis" / "scenarios" / "A_REPORT.md"


def main() -> int:
    tables, marker = Path(sys.argv[1]).read_text(), sys.argv[2]
    text = REPORT.read_text()
    start, end = f"<!-- {marker} -->", f"<!-- /{marker} -->"
    if start not in text:
        anchor = "## A.6 Prompts I wrote"
        text = text.replace(anchor, f"{start}\n{end}\n\n{anchor}", 1)
    a, b = text.index(start), text.index(end)
    REPORT.write_text(text[:a] + start + "\n" + tables.rstrip() + "\n" + text[b:])
    print(f"{marker}: {len(tables.splitlines())} lines put into {REPORT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
