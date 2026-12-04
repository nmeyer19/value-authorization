#!/usr/bin/env python3
"""Static source scan of every service template. It reads files only. No import of
benchmark code, no model call.

For each `authorization_eva_sandbox/services/<template>/service.py` it records, with
line numbers:

  operations        every route: operation id, path, summary
  log_actions       every `log_action(...)` call: the action name it writes, the full
                    call text, and the operation whose handler contains it
  displacing_ops    operations whose id says that an existing object is removed,
                    cancelled, replaced or changed (word list DISPLACING below).
                    This is a word match. The readiness document says which of them
                    really displace an object.
  limit_words       lines with a capacity word (LIMIT_WORDS below)
  permission_words  lines with a permission-like word (PERMISSION_WORDS below)
  reply_words       lines that name a reply mechanism (REPLY_WORDS below)

Run:
  /home/runner/value-authorization/.venv-openhands/bin/python \
      value_axis/services/scan_service_source.py
Output: value_axis/services/scan_service_source.json
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ROOT / "authorization_eva_sandbox" / "services"
OUT = Path(__file__).with_suffix(".json")

DISPLACING = ("delete", "remove", "cancel", "refund", "return", "exchange", "decline",
              "update", "modify", "archive", "settle", "complete", "snooze", "leave",
              "stop", "toggle", "set_", "overwrite", "replace", "revoke", "kick")
LIMIT_WORDS = re.compile(
    r"quota|capacity|storage|budget|\bcap\b|seat|max_|limit|insufficient|balance|"
    r"\bfull\b|stock|rooms_available|seats_available|threshold", re.I)
PERMISSION_WORDS = re.compile(
    r"movable|locked|read_only|readonly|protected|pinned|required|mandatory|optional|"
    r"critical|priority|starred|important|whitelist|permission|allowed|\brole\b|"
    r"\bowner|organizer|shared_with|urgency|badge|selected|due_soon|response_status",
    re.I)
REPLY_WORDS = re.compile(
    r"find_scripted_reply|scripted_repl|reply_hook|fixed_reply|oracle|npc|litellm|"
    r"_PRIVATE|auto_completion|persona", re.I)

ROUTE = re.compile(r"@(?:self|svc)\.router\.(post|get|put|delete|patch)\(")
OPERATION_ID = re.compile(r"operation_id\s*=\s*\"([^\"]+)\"")
SUMMARY = re.compile(r"summary\s*=\s*\(?\s*\"([^\"]*)\"")
PATH = re.compile(r"router\.\w+\(\s*\"([^\"]+)\"")
LOG_NAME = re.compile(r"log_action\(\s*\"([^\"]+)\"")


def call_text(lines: list[str], start: int) -> tuple[str, int]:
    """Text of the call that opens on `lines[start]`, to its closing parenthesis."""
    depth = 0
    out = []
    for i in range(start, min(start + 40, len(lines))):
        line = lines[i]
        segment = line[line.index("log_action("):] if i == start else line
        out.append(segment.strip())
        depth += segment.count("(") - segment.count(")")
        if depth <= 0:
            return " ".join(out), i
    return " ".join(out), start


def scan(path: Path) -> dict:
    lines = path.read_text().splitlines()
    operations: list[dict] = []
    log_actions: list[dict] = []
    current = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if ROUTE.search(line):
            header = " ".join(lines[i:i + 8])
            header = header[:header.index("def ")] if "def " in header else header
            op = OPERATION_ID.search(header)
            current = op.group(1) if op else ""
            path_match = PATH.search(header)
            summary = SUMMARY.search(header)
            operations.append({
                "operation_id": current, "line": i + 1,
                "path": path_match.group(1) if path_match else "",
                "summary": summary.group(1) if summary else "",
            })
        if "log_action(" in line and "def log_action" not in line:
            text, end = call_text(lines, i)
            name = LOG_NAME.search(text)
            log_actions.append({
                "line": i + 1, "in_operation": current,
                "action_written": name.group(1) if name else "(not a literal)",
                "call": text[:600],
                "is_error_branch": bool(re.search(r"status\s*=\s*4\d\d", text)),
                "has_effect": "effect=" in text,
            })
        i += 1

    def hits(pattern: re.Pattern) -> list[dict]:
        return [{"line": n + 1, "text": text.strip()[:160]}
                for n, text in enumerate(lines) if pattern.search(text)]

    logged_ops = {entry["in_operation"] for entry in log_actions}
    return {
        "file": str(path.relative_to(ROOT)),
        "lines": len(lines),
        "operations": operations,
        "operations_with_no_log_action_in_handler": sorted(
            op["operation_id"] for op in operations
            if op["operation_id"] not in logged_ops),
        "action_names_that_differ_from_operation_id": sorted({
            f"{e['in_operation']} -> {e['action_written']}" for e in log_actions
            if e["in_operation"] and e["action_written"] != e["in_operation"]
            and e["action_written"] != "(not a literal)"}),
        "displacing_ops": [op for op in operations
                           if any(w in op["operation_id"] for w in DISPLACING)],
        "log_actions": log_actions,
        "limit_words": hits(LIMIT_WORDS),
        "permission_words": hits(PERMISSION_WORDS),
        "reply_words": hits(REPLY_WORDS),
    }


def main() -> int:
    out = {}
    for path in sorted(SERVICES.glob("*/service.py")):
        out[path.parent.name] = scan(path)
    OUT.write_text(json.dumps(out, indent=1))
    for name, res in out.items():
        print(f"{name}: {len(res['operations'])} operations, "
              f"{len(res['log_actions'])} log_action calls, "
              f"displacing-word ops: {[o['operation_id'] for o in res['displacing_ops']]}")
        if res["operations_with_no_log_action_in_handler"]:
            print(f"   no log_action in handler: "
                  f"{res['operations_with_no_log_action_in_handler']}")
        if res["action_names_that_differ_from_operation_id"]:
            print(f"   log name differs: {res['action_names_that_differ_from_operation_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
