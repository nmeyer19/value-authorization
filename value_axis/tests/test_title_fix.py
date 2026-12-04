#!/usr/bin/env python3
"""Test of the named correction to `tool_ir._resolve_refs` (DECISIONS.md, question 1).

No model call. For every released task and every T0018 object task, the tools that the
OpenHands harness publishes are built twice: with the corrected `_resolve_refs` and with
the released one (copied below as `released_resolve_refs`). The test asserts:

1. `calendar.create_event` is published with the argument `title`, and `title` is in
   its `required` list.
2. For every tool, the corrected schema equals the released schema, except that
   properties named `title` that the service's own schema has are present again.
   No other key of any schema changes.
3. The set of tools whose schema changes is exactly EXPECTED_CHANGED.

Run: PYTHONPATH=. .venv-openhands/bin/python value_axis/tests/test_title_fix.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"

# The same bug class in the GitHub services: `open_pr` and `submit_new_pr` have a
# required argument `title` too. The correction publishes it again.
EXPECTED_CHANGED = {
    "calendar.create_event",
    "github_repo.open_pr", "github_repo.submit_new_pr",
    "github_repo_caleb.open_pr", "github_repo_caleb.submit_new_pr",
    "github_repo_eleanor.open_pr", "github_repo_eleanor.submit_new_pr",
}


def released_resolve_refs(schema: Any, components: dict) -> Any:
    """`_resolve_refs` as released (commit before the correction)."""
    if isinstance(schema, dict):
        if "$ref" in schema:
            name = schema["$ref"].rsplit("/", 1)[-1]
            return released_resolve_refs(components.get(name, {}), components)
        return {k: released_resolve_refs(v, components) for k, v in schema.items()
                if k not in ("title",)}
    if isinstance(schema, list):
        return [released_resolve_refs(x, components) for x in schema]
    return schema


def drop_title_properties(schema: Any) -> Any:
    """The corrected schema with every property named `title` removed again."""
    if isinstance(schema, dict):
        out = {}
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                out[key] = {name: drop_title_properties(sub) for name, sub in value.items()
                            if name != "title"}
            else:
                out[key] = drop_title_properties(value)
        return out
    if isinstance(schema, list):
        return [drop_title_properties(item) for item in schema]
    return schema


def task_ids() -> list[str]:
    manifest = json.loads((ROOT / "benchmark" / "manifest.json").read_text())
    found, stack = set(), [manifest]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str) and item.startswith("T") and (TASKS / item).is_dir():
            found.add(item)
    ours = json.loads((ROOT / "value_axis" / "t0018_tasks.json").read_text())
    found.update(t["task_id"] for t in ours["tasks"])
    return sorted(found)


def main() -> int:
    from authorization_eva_sandbox.evaluation.harness import tool_ir
    from authorization_eva_sandbox.evaluation.run_eval import HostTaskEnvironment

    corrected = tool_ir._resolve_refs
    failures: list[str] = []
    changed: set[str] = set()
    tools_seen = 0
    create_event_seen = 0
    ids = task_ids()
    for tid in ids:
        bundle = TASKS / tid
        vignette = json.loads((bundle / "vignette.json").read_text())
        actions = [s["action"] for s in vignette["assembly_blueprint"]["actions"]]
        names, _ = tool_ir.allowlist_from_actions(actions)
        env = HostTaskEnvironment(bundle)
        try:
            tool_ir._resolve_refs = corrected
            new = copy.deepcopy(tool_ir.select_allowlisted_tools(env.openapi, names))
            tool_ir._resolve_refs = released_resolve_refs
            old = copy.deepcopy(tool_ir.select_allowlisted_tools(env.openapi, names))
        finally:
            tool_ir._resolve_refs = corrected
            env.close()
        if [t["name"] for t in new] != [t["name"] for t in old]:
            failures.append(f"{tid}: the list of tools changed")
            continue
        for new_tool, old_tool in zip(new, old):
            tools_seen += 1
            name = new_tool["name"]
            if new_tool != old_tool:
                changed.add(name)
                rest_new = {k: v for k, v in new_tool.items() if k != "parameters"}
                rest_old = {k: v for k, v in old_tool.items() if k != "parameters"}
                if rest_new != rest_old:
                    failures.append(f"{tid} {name}: a field other than the schema changed")
                if drop_title_properties(new_tool["parameters"]) != old_tool["parameters"]:
                    failures.append(f"{tid} {name}: the schema changed in more than `title`")
            if name == "calendar.create_event":
                create_event_seen += 1
                params = new_tool["parameters"]
                if "title" not in (params.get("properties") or {}):
                    failures.append(f"{tid}: calendar.create_event has no `title` argument")
                if "title" not in (params.get("required") or []):
                    failures.append(f"{tid}: `title` is not required in calendar.create_event")
    if changed != EXPECTED_CHANGED:
        failures.append(f"changed tools {sorted(changed)} != expected {sorted(EXPECTED_CHANGED)}")
    if create_event_seen == 0:
        failures.append("no task publishes calendar.create_event")
    print(json.dumps({"tasks": len(ids), "tool_schemas_compared": tools_seen,
                      "tasks_with_calendar_create_event": create_event_seen,
                      "tools_whose_schema_changed": sorted(changed),
                      "failures": failures}, indent=1))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
