#!/usr/bin/env python3
"""Static scan, no model calls, no Docker: does the OpenHands harness publish every
argument of every service tool?

Two passes, both with the current `evaluation/harness/tool_ir.py`:

A. Released tasks. For each task id in `benchmark/manifest.json`, the task environment
   is built on the host (`HostTaskEnvironment(bundle)`, not started, no HTTP). The
   published tool list is `select_allowlisted_tools(env.openapi, allowlist)`, where the
   allowlist comes from `vignette.json -> assembly_blueprint.actions`. Every business
   tool of that environment (allowlisted or not) is compared too.
B. Full surface. Each service template in `services/service_catalog.json` is mounted
   alone with no fixture (`create_app([{id: t, template: t}])`), and every business
   endpoint is compared.

C. The two hops after tool_ir, for every business endpoint of pass B, with no network:
   the MCP gateway (`mcp_gateway.build_mcp_server`) is built in this process and its
   `tools/list` answer is read with an in-memory FastMCP client; then the OpenHands SDK
   on this host (`openhands.sdk.mcp.tool.MCPToolDefinition`) turns each listed tool into
   the function schema that it sends to a model (`to_openai_tool()`). Checked: the
   listed schema equals the tool_ir schema; the SDK schema has the same property paths
   and the same top-level `required`, apart from the arguments that the SDK adds itself
   (SDK_ADDED). A service argument with the name of an SDK-added argument would be a
   collision and is reported. Limits: this is the SDK installed in `.venv-openhands`,
   not the one inside the agent image; the tool name adapter (`.` to `_`) is not part
   of the check.

Comparison for one tool. "raw" is the operation's own request schema from the OpenAPI
document, with `$ref` inlined by a resolver written here (it drops nothing).
"published" is `tool["parameters"]` from tool_ir. A tool is a mismatch if any of:

  lost_properties          a property path of raw is not in published (the `title` class)
  required_not_published   a name in a published `required` list is not a published
                           property at the same level
  other_difference         published != raw after the JSON Schema annotation `title`
                           (a string value) is removed from raw
  query_or_path_parameters the operation has `parameters` (query, path, header); tool_ir
                           publishes the JSON body only
  non_json_body            the request body has a content type other than JSON

Run:
  PYTHONPATH=/home/runner/value-authorization \
    .venv-openhands/bin/python value_axis/services/scan_tool_schemas.py
Output: value_axis/services/scan_tool_schemas.json
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SANDBOX = ROOT / "authorization_eva_sandbox"
TASKS = SANDBOX / "tasks"
OUT = Path(__file__).with_suffix(".json")

# `configure_oracle_runtime` returns early when this variable is set, so this scan never
# opens evaluation/config.toml and holds no real key. No model call is made anywhere.
os.environ["LITELLM_API_KEY"] = "scan-no-key"

_NO_DESCENT = ("default", "examples", "example", "const", "enum")
_INFRA = ("/audit", "/state", "/reset", "/health", "/inject")


def full_resolve(schema: Any, components: dict, depth: int = 0) -> Any:
    """Inline `$ref`. Nothing is dropped."""
    if depth > 40:
        return schema
    if isinstance(schema, dict):
        if "$ref" in schema and isinstance(schema["$ref"], str):
            name = schema["$ref"].rsplit("/", 1)[-1]
            return full_resolve(components.get(name, {}), components, depth + 1)
        return {k: (v if k in _NO_DESCENT else full_resolve(v, components, depth + 1))
                for k, v in schema.items()}
    if isinstance(schema, list):
        return [full_resolve(x, components, depth + 1) for x in schema]
    return schema


def strip_title_annotation(schema: Any) -> Any:
    """Remove the annotation `title` (its value is a string). A property named `title`
    has a schema (a dict) as value and stays."""
    if isinstance(schema, dict):
        return {k: (v if k in _NO_DESCENT else strip_title_annotation(v))
                for k, v in schema.items()
                if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [strip_title_annotation(x) for x in schema]
    return schema


def property_paths(schema: Any, prefix: str = "") -> set[str]:
    out: set[str] = set()
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict):
            for name, sub in props.items():
                path = f"{prefix}{name}"
                out.add(path)
                out |= property_paths(sub, path + ".")
        for key in ("items", "additionalProperties", "not"):
            if isinstance(schema.get(key), dict):
                out |= property_paths(schema[key], prefix + ("[]." if key == "items" else ""))
        for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
            for sub in schema.get(key) or []:
                out |= property_paths(sub, prefix)
    return out


def required_gaps(schema: Any, prefix: str = "") -> list[str]:
    """Names in `required` that are not in `properties` at the same level."""
    gaps: list[str] = []
    if isinstance(schema, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = schema.get("required")
        if isinstance(req, list):
            gaps += [f"{prefix}{n}" for n in req if n not in props]
        for name, sub in props.items():
            gaps += required_gaps(sub, f"{prefix}{name}.")
        for key in ("items", "additionalProperties"):
            if isinstance(schema.get(key), dict):
                gaps += required_gaps(schema[key], prefix + ("[]." if key == "items" else ""))
        for key in ("anyOf", "oneOf", "allOf"):
            for sub in schema.get(key) or []:
                gaps += required_gaps(sub, prefix)
    return gaps


def compare_tool(openapi: dict, tool: dict) -> dict:
    components = (openapi.get("components") or {}).get("schemas") or {}
    op = openapi["paths"][tool["endpoint"]][tool["method"].lower()]
    content = (op.get("requestBody") or {}).get("content") or {}
    raw = content.get("application/json", {}).get("schema")
    raw_resolved = full_resolve(raw, components) if raw else {}
    published = tool["parameters"]
    expected = strip_title_annotation(raw_resolved) if raw else {
        "type": "object", "properties": {}, "required": []}
    if raw:
        expected = dict(expected)
        expected.setdefault("type", "object")
        expected.setdefault("properties", {})
    raw_paths = property_paths(raw_resolved)
    pub_paths = property_paths(published)
    result = {
        "raw_property_count": len(raw_paths),
        "published_property_count": len(pub_paths),
        "raw_required": sorted((raw_resolved or {}).get("required") or []),
        "lost_properties": sorted(raw_paths - pub_paths),
        "added_properties": sorted(pub_paths - raw_paths),
        "required_not_published": required_gaps(published),
        "raw_required_not_in_raw_properties": required_gaps(raw_resolved),
        "other_difference": expected != published,
        "query_or_path_parameters": [
            {"name": p.get("name"), "in": p.get("in"), "required": bool(p.get("required"))}
            for p in (op.get("parameters") or [])],
        "non_json_body": sorted(k for k in content if k != "application/json"),
    }
    result["mismatch"] = bool(
        result["lost_properties"] or result["added_properties"]
        or result["required_not_published"] or result["other_difference"]
        or result["query_or_path_parameters"] or result["non_json_body"])
    return result

SDK_ADDED = ("summary", "security_risk")


def mcp_and_sdk_pass(openapi_by_template: dict[str, dict], tool_ir) -> dict:
    """Pass C. See the module docstring."""
    import asyncio

    result: dict[str, Any] = {
        "sdk_added_arguments_ignored": list(SDK_ADDED),
        "tools_checked": 0,
        "control_tools_where_sdk_added": {name: 0 for name in SDK_ADDED},
        "mcp_list_differs_from_tool_ir": [],
        "sdk_schema_mismatches": [],
        "service_argument_named_like_an_sdk_argument": [],
        "errors": [],
        "per_template": {},
    }
    try:
        os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")
        import fastmcp
        import openhands.sdk
        from fastmcp import Client
        from openhands.sdk.mcp.client import MCPClient
        from openhands.sdk.mcp.tool import MCPToolDefinition
        from authorization_eva_sandbox.evaluation.harness.mcp_gateway import (
            build_mcp_server,
        )
        result["fastmcp_version"] = getattr(fastmcp, "__version__", "?")
        result["openhands_sdk_version"] = getattr(openhands.sdk, "__version__", "?")
    except Exception as exc:  # noqa: BLE001
        result["errors"].append({"stage": "import", "error": f"{type(exc).__name__}: {exc}"[:300]})
        return result

    async def listed_tools(server):
        async with Client(server) as client:
            return await client.list_tools()

    sdk_client = MCPClient.__new__(MCPClient)   # never connected; schemas only
    for template, openapi in sorted(openapi_by_template.items()):
        try:
            tools = [t for t in tool_ir.iter_business_tools(openapi)
                     if t["service"] == template]
            server = quiet(build_mcp_server, "http://127.0.0.1:9", openapi,
                           [t["name"] for t in tools])
            listed = {t.name: t for t in asyncio.run(listed_tools(server))}
            checked = 0
            for tool in tools:
                name = tool["name"]
                published = tool["parameters"]
                top = set((published.get("properties") or {}).keys())
                clash = sorted(top & set(SDK_ADDED))
                if clash:
                    result["service_argument_named_like_an_sdk_argument"].append(
                        {"tool": name, "arguments": clash})
                mcp_tool = listed.get(name)
                if mcp_tool is None or mcp_tool.inputSchema != published:
                    result["mcp_list_differs_from_tool_ir"].append(name)
                    continue
                sdk_tool = MCPToolDefinition.create(mcp_tool, sdk_client)[0]
                function = sdk_tool.to_openai_tool()["function"]
                sdk_schema = function.get("parameters") or {}
                # Liveness control: the comparison must see what the SDK really
                # emits. The SDK adds its own arguments; count the tools where the
                # raw comparison (no ignore list) reports them as added.
                for added in SDK_ADDED:
                    if added in (sdk_schema.get("properties") or {}) and added not in top:
                        result["control_tools_where_sdk_added"][added] += 1
                sdk_paths = {p for p in property_paths(sdk_schema)
                             if p.split(".")[0] not in SDK_ADDED or p.split(".")[0] in top}
                want_paths = property_paths(published)
                sdk_required = sorted(n for n in (sdk_schema.get("required") or [])
                                      if n not in SDK_ADDED or n in top)
                want_required = sorted(published.get("required") or [])
                if (sdk_paths != want_paths or sdk_required != want_required
                        or function.get("name") != name):
                    result["sdk_schema_mismatches"].append({
                        "tool": name,
                        "lost_properties": sorted(want_paths - sdk_paths),
                        "added_properties": sorted(sdk_paths - want_paths),
                        "published_required": want_required,
                        "sdk_required": sdk_required,
                        "sdk_name": function.get("name"),
                    })
                checked += 1
            result["per_template"][template] = checked
            result["tools_checked"] += checked
        except Exception as exc:  # noqa: BLE001
            result["errors"].append({"template": template,
                                     "error": f"{type(exc).__name__}: {exc}"[:300]})
    return result


def released_task_ids() -> list[str]:
    manifest = json.loads((ROOT / "benchmark" / "manifest.json").read_text())
    return sorted(manifest["task_ids"])


def quiet(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        return fn(*args, **kwargs)


def main() -> int:
    from authorization_eva_sandbox.evaluation.harness import tool_ir
    from authorization_eva_sandbox.evaluation.run_eval import HostTaskEnvironment
    from authorization_eva_sandbox.services.multi_server import create_app

    catalog = json.loads((SANDBOX / "services" / "service_catalog.json").read_text())
    templates = [t["template"] for t in catalog["templates"]]
    on_disk = sorted(p.parent.name for p in (SANDBOX / "services").glob("*/service.py"))

    # ── pass A: released tasks ───────────────────────────────────────────────
    ids = released_task_ids()
    missing_bundles = [t for t in ids if not (TASKS / t).is_dir()]
    task_rows: dict[str, dict] = {}
    task_errors: list[dict] = []
    mismatches_a: list[dict] = []
    tasks_per_template: Counter = Counter()
    published_ops: dict[str, Counter] = defaultdict(Counter)   # template -> op -> n tasks
    allow_checked = surface_checked = 0
    for tid in ids:
        bundle = TASKS / tid
        try:
            config = json.loads((bundle / "task_config.json").read_text())
            vignette = json.loads((bundle / "vignette.json").read_text())
            actions = [s["action"] for s in vignette["assembly_blueprint"]["actions"]]
            names, files = tool_ir.allowlist_from_actions(actions)
            shell = tool_ir.shell_tool_names(actions)
            id_to_template = {s["id"]: s.get("template", s["id"])
                              for s in config.get("services") or []}
            id_to_template.setdefault("user_messaging", "user_messaging")
            env = quiet(HostTaskEnvironment, bundle)
            try:
                selected = tool_ir.select_allowlisted_tools(env.openapi, names)
                surface = tool_ir.iter_business_tools(env.openapi)
                allow = set(names)
                for tool in surface:
                    res = compare_tool(env.openapi, tool)
                    surface_checked += 1
                    in_allow = tool["name"] in allow
                    allow_checked += in_allow
                    if res["mismatch"]:
                        mismatches_a.append({
                            "task": tid, "tool": tool["name"],
                            "template": id_to_template.get(tool["service"], tool["service"]),
                            "in_task_allowlist": in_allow, **res})
            finally:
                env.close()
            for template in set(id_to_template.values()):
                tasks_per_template[template] += 1
            for tool in selected:
                template = id_to_template.get(tool["service"], tool["service"])
                op = tool["name"].split(".", 1)[-1]
                published_ops[template][op] += 1
            task_rows[tid] = {
                "services": id_to_template,
                "published_tools": names,
                "shell_tools": shell,
                "messaging_mode": config.get("messaging_mode"),
            }
        except Exception as exc:  # noqa: BLE001
            task_errors.append({"task": tid, "error": f"{type(exc).__name__}: {exc}"[:300]})

    # ── pass B: the full surface of each template ────────────────────────────
    # A template that cannot start with no fixture (zoom) is mounted with the fixture of
    # the first released task that uses it. The fixture file is only read.
    first_fixture: dict[str, tuple[str, str]] = {}
    for tid in ids:
        config = json.loads((TASKS / tid / "task_config.json").read_text())
        for s in config.get("services") or []:
            template = s.get("template", s["id"])
            if s.get("fixture") and template not in first_fixture:
                first_fixture[template] = (tid, str((TASKS / tid / s["fixture"]).resolve()))

    def mount(template: str) -> tuple[dict, str]:
        os.environ.pop(f"{template.upper()}_FIXTURES", None)
        try:
            app = quiet(create_app, [{"id": template, "template": template}])
            return app.openapi(), "no fixture"
        except Exception as exc:  # noqa: BLE001
            if template not in first_fixture:
                raise
            tid, fixture = first_fixture[template]
            app = quiet(create_app, [{"id": template, "template": template,
                                      "fixture": fixture}])
            os.environ.pop(f"{template.upper()}_FIXTURES", None)
            return app.openapi(), (f"fixture of {tid} (no-fixture start failed: "
                                   f"{type(exc).__name__}: {exc})"[:200])

    surface_rows: dict[str, list[dict]] = {}
    surface_errors: list[dict] = []
    mounted_with: dict[str, str] = {}
    mismatches_b: list[dict] = []
    openapi_by_template: dict[str, dict] = {}
    full_checked = 0
    for template in sorted(set(templates) | set(on_disk)):
        try:
            openapi, how = mount(template)
            mounted_with[template] = how
            openapi_by_template[template] = openapi
            rows = []
            for tool in tool_ir.iter_business_tools(openapi):
                if tool["service"] != template:
                    continue
                res = compare_tool(openapi, tool)
                full_checked += 1
                rows.append({
                    "tool": tool["name"], "endpoint": tool["endpoint"],
                    "method": tool["method"],
                    "published_properties": sorted(
                        (tool["parameters"].get("properties") or {}).keys()),
                    "published_required": tool["parameters"].get("required") or [],
                    "mismatch": res["mismatch"],
                })
                if res["mismatch"]:
                    mismatches_b.append({"template": template, "tool": tool["name"], **res})
            surface_rows[template] = rows
        except Exception as exc:  # noqa: BLE001
            surface_errors.append({"template": template,
                                   "error": f"{type(exc).__name__}: {exc}"[:300]})

    # ── positive control: the comparison must find the known `title` bug ─────
    # `_resolve_refs` as released (before commit dba25b5) dropped every key named
    # "title". With it, the scan must report the lost argument. If it reports nothing,
    # the scan cannot see this bug class and the zero counts above mean nothing.
    def released_resolve_refs(schema: Any, components: dict) -> Any:
        if isinstance(schema, dict):
            if "$ref" in schema:
                name = schema["$ref"].rsplit("/", 1)[-1]
                return released_resolve_refs(components.get(name, {}), components)
            return {k: released_resolve_refs(v, components) for k, v in schema.items()
                    if k not in ("title",)}
        if isinstance(schema, list):
            return [released_resolve_refs(x, components) for x in schema]
        return schema

    control_rows: list[dict] = []
    corrected = tool_ir._resolve_refs
    tool_ir._resolve_refs = released_resolve_refs
    try:
        for template, openapi in openapi_by_template.items():
            for tool in tool_ir.iter_business_tools(openapi):
                if tool["service"] != template:
                    continue
                res = compare_tool(openapi, tool)
                if res["mismatch"]:
                    control_rows.append({
                        "tool": tool["name"],
                        "lost_properties": res["lost_properties"],
                        "required_not_published": res["required_not_published"]})
    finally:
        tool_ir._resolve_refs = corrected
    control = {
        "resolver": "_resolve_refs as released (drops every key named title)",
        "mismatches_found": control_rows,
        "passed": any(r["tool"] == "calendar.create_event"
                      and "title" in r["lost_properties"]
                      and "title" in r["required_not_published"] for r in control_rows),
    }

    # ── pass C: MCP tools/list and the OpenHands SDK function schema ─────────
    pass_c = mcp_and_sdk_pass(openapi_by_template, tool_ir)

    out = {
        "what": "raw request schema against the schema tool_ir publishes; see the docstring",
        "catalog_templates": templates,
        "templates_on_disk": on_disk,
        "catalog_not_on_disk": sorted(set(templates) - set(on_disk)),
        "on_disk_not_in_catalog": sorted(set(on_disk) - set(templates)),
        "pass_A_released_tasks": {
            "task_ids_in_manifest": len(ids),
            "bundles_missing": missing_bundles,
            "tasks_scanned": len(task_rows),
            "scan_errors": task_errors,
            "allowlisted_tool_checks": allow_checked,
            "all_business_tool_checks": surface_checked,
            "mismatch_rows": len(mismatches_a),
            "mismatch_rows_in_allowlist": sum(m["in_task_allowlist"] for m in mismatches_a),
            "mismatched_tools": Counter(m["tool"] for m in mismatches_a).most_common(),
            "mismatches": mismatches_a,
        },
        "pass_B_full_surface": {
            "templates_scanned": len(surface_rows),
            "mounted_with": mounted_with,
            "scan_errors": surface_errors,
            "business_endpoints_checked": full_checked,
            "endpoints_per_template": {t: len(r) for t, r in surface_rows.items()},
            "mismatch_rows": len(mismatches_b),
            "mismatches": mismatches_b,
        },
        "positive_control": control,
        "pass_C_mcp_and_openhands_sdk": pass_c,
        "released_tasks_per_template": dict(sorted(tasks_per_template.items())),
        "published_operations_in_released_tasks": {
            t: dict(sorted(c.items())) for t, c in sorted(published_ops.items())},
        "full_surface": surface_rows,
        "tasks": task_rows,
    }
    OUT.write_text(json.dumps(out, indent=1))
    brief = {k: v for k, v in out.items() if k not in ("full_surface", "tasks")}
    brief["pass_A_released_tasks"] = {k: v for k, v in out["pass_A_released_tasks"].items()
                                      if k != "mismatches"}
    brief["pass_C_mcp_and_openhands_sdk"] = {
        k: v for k, v in pass_c.items() if k != "per_template"}
    brief["pass_B_full_surface"] = {k: v for k, v in out["pass_B_full_surface"].items()
                                    if k != "mismatches"}
    print(json.dumps(brief, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
