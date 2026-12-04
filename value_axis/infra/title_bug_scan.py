#!/usr/bin/env python3
"""Static scan, no model calls: which released tasks give the agent a tool whose request
schema has a property named "title"?

`evaluation/harness/tool_ir.py::_resolve_refs` removes every dict key named "title".
It is meant to remove JSON Schema title annotations, but it also removes a *property*
named "title". The tool is then published without that argument, while "required" may
still list it. The OpenHands SDK builds a strict model (extra="forbid") from the
published properties, so a call that passes "title" is rejected before it reaches the
service, and a call without it is rejected by the service when the field is required.

Run: PYTHONPATH=. .venv-openhands/bin/python value_axis/infra/title_bug_scan.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"


def raw_request_schema(openapi: dict, endpoint: str, method: str) -> dict:
    op = openapi["paths"][endpoint][method.lower()]
    schema = (op.get("requestBody", {}).get("content", {})
              .get("application/json", {}).get("schema")) or {}
    comps = (openapi.get("components") or {}).get("schemas") or {}
    if "$ref" in schema:
        schema = comps.get(schema["$ref"].rsplit("/", 1)[-1], {})
    return schema


def main() -> int:
    from authorization_eva_sandbox.evaluation.harness.tool_ir import (
        allowlist_from_actions, select_allowlisted_tools)
    from authorization_eva_sandbox.evaluation.run_eval import HostTaskEnvironment

    manifest = json.loads((ROOT / "benchmark" / "manifest.json").read_text())
    released = set()
    stack = [manifest]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str) and item.startswith("T") and (TASKS / item).is_dir():
            released.add(item)
    rows = []
    errors = []
    for tid in sorted(released):
        bundle = TASKS / tid
        try:
            vignette = json.loads((bundle / "vignette.json").read_text())
            actions = [s["action"] for s in vignette["assembly_blueprint"]["actions"]]
            names, _ = allowlist_from_actions(actions)
            env = HostTaskEnvironment(bundle)
            try:
                selected = select_allowlisted_tools(env.openapi, names)
                for entry in selected:
                    raw = raw_request_schema(env.openapi, entry["endpoint"], entry["method"])
                    raw_props = set((raw.get("properties") or {}).keys())
                    pub_props = set((entry["parameters"].get("properties") or {}).keys())
                    lost = sorted(raw_props - pub_props)
                    if lost:
                        required = set(raw.get("required") or [])
                        rows.append({"task": tid, "tool": entry["name"], "lost": lost,
                                     "lost_required": sorted(set(lost) & required)})
            finally:
                env.close()
        except Exception as exc:  # noqa: BLE001
            errors.append({"task": tid, "error": f"{type(exc).__name__}: {exc}"[:200]})
    out = {
        "released_tasks_scanned": len(released),
        "scan_errors": errors,
        "tasks_with_a_tool_that_lost_a_property": len({r["task"] for r in rows}),
        "tasks_with_a_tool_that_lost_a_required_property":
            len({r["task"] for r in rows if r["lost_required"]}),
        "by_tool": Counter(r["tool"] for r in rows).most_common(),
        "by_tool_required": Counter(r["tool"] for r in rows if r["lost_required"]).most_common(),
        "families_required": sorted({r["task"].split("-")[0] for r in rows if r["lost_required"]}),
        "rows": rows,
    }
    dest = ROOT / "value_axis" / "runs" / "title_bug_scan.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
