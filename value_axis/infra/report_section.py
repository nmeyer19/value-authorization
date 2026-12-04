#!/usr/bin/env python3
"""Replace one marked section of value_axis/REPORT.md.

A section is the text between <!-- NAME:START --> and <!-- NAME:END -->.
Usage: python value_axis/infra/report_section.py NAME <file with the new text | ->
"""
import sys
from pathlib import Path

report = Path(__file__).resolve().parents[1] / "REPORT.md"
name = sys.argv[1]
new = sys.stdin.read() if sys.argv[2] == "-" else Path(sys.argv[2]).read_text()
text = report.read_text()
start, end = f"<!-- {name}:START -->", f"<!-- {name}:END -->"
if text.count(start) != 1 or text.count(end) != 1:
    raise SystemExit(f"marker {name} not found exactly once")
i, j = text.index(start) + len(start), text.index(end)
inline = "\n" not in text[i:j]
report.write_text(text[:i] + (new.strip() if inline else "\n" + new.strip() + "\n") + text[j:])
print(f"section {name} replaced ({len(new)} characters)")
