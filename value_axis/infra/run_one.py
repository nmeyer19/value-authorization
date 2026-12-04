#!/usr/bin/env python3
"""Run one task through the benchmark's own runner, `evaluation/run_eval.py`.

This wrapper changes no benchmark file. It does three things:

1. It puts `value_axis/infra/bin` first in PATH (the `docker` wrapper for a Linux host).
2. It adds one host-side log file to each run: `events_full_<task>.json`. The released
   runner writes `agentprompt_traj_<task>.json` twice: during the run as full JSON
   events, and at the end as `str(event)`, which cuts the agent's thought and its
   reasoning text. The added file keeps the full JSON events (thought,
   `reasoning_content`, `thinking_blocks`). Nothing is added to the agent's run.
3. EXPLORATORY ONLY: with `--title-fix` it replaces `tool_ir._resolve_refs` in memory
   with a version that keeps a tool argument named "title". The flag is refused unless
   the output directory is under `value_axis/exploratory/`. See LOG.md, 2026-12-04.

4. With `--reasoning-summary auto` it sets the SDK field `LLM.reasoning_summary` for
   models on the OpenAI Responses API (GPT-5.6 Sol), so the run logs a reasoning
   summary. See install_reasoning_summary.

Usage (the arguments after the flags go to run_eval.py unchanged):
  .venv-openhands/bin/python value_axis/infra/run_one.py \
      --task authorization_eva_sandbox/tasks/<task> --profile <profile> --outputs <dir>
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPLORATORY = (ROOT / "value_axis" / "exploratory").resolve()


def install_full_event_log() -> None:
    from authorization_eva_sandbox.evaluation import run_eval

    base = run_eval.HostNativeTrajectory

    class FullEventTrajectory(base):  # type: ignore[misc, valid-type]
        def __init__(self, outputs_path, task_short_name, agent_workspace):
            self.full_path = Path(outputs_path) / f"events_full_{task_short_name}.json"
            super().__init__(outputs_path, task_short_name, agent_workspace)

        def _write(self) -> None:
            super()._write()
            temporary = self.full_path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(self.events, indent=1, default=str))
            os.replace(temporary, self.full_path)

    run_eval.HostNativeTrajectory = FullEventTrajectory


_PROPERTY_MAPS = ("properties", "patternProperties", "$defs", "definitions")


def resolve_refs_keep_title_property(schema, components, _names_are_keys: bool = False):
    """`tool_ir._resolve_refs`, except that a key is not dropped when it is a property name.

    In the original, `{"properties": {"title": {...}}}` loses the argument `title`,
    because every dict key named "title" is removed. Here "title" is removed only where
    it is a JSON Schema annotation, not inside a map from names to schemas.
    """
    if isinstance(schema, dict):
        if not _names_are_keys and "$ref" in schema:
            name = schema["$ref"].rsplit("/", 1)[-1]
            return resolve_refs_keep_title_property(components.get(name, {}), components)
        out = {}
        for key, value in schema.items():
            if not _names_are_keys and key == "title":
                continue
            out[key] = resolve_refs_keep_title_property(
                value, components,
                _names_are_keys=(not _names_are_keys and key in _PROPERTY_MAPS),
            )
        return out
    if isinstance(schema, list):
        return [resolve_refs_keep_title_property(item, components) for item in schema]
    return schema


def install_title_fix() -> None:
    from authorization_eva_sandbox.evaluation.harness import tool_ir

    tool_ir._resolve_refs = resolve_refs_keep_title_property


def install_reasoning_summary(level: str) -> None:
    """Ask the OpenAI Responses API for a reasoning summary (handoff 6.2).

    The SDK has the field `LLM.reasoning_summary`, but the benchmark's profile loader
    (`harness/openhands/llm.py::llm_from_profile`) does not pass it, and config.toml
    cannot set it without losing the effort (`extra_body.reasoning` replaces the whole
    `reasoning` object of the request). This sets the SDK field on the LLM that the
    loader returns, only for a model that uses the Responses API. The prompt, the
    tools and the effort are unchanged.
    """
    from authorization_eva_sandbox.evaluation.harness.openhands import bundle

    original = bundle.llm_from_profile

    def with_summary(profile):
        llm = original(profile)
        if llm.uses_responses_api():
            llm = llm.model_copy(update={"reasoning_summary": level})
        return llm

    bundle.llm_from_profile = with_summary


def main(argv: list[str]) -> int:
    title_fix = "--title-fix" in argv
    argv = [a for a in argv if a != "--title-fix"]
    summary_level = None
    if "--reasoning-summary" in argv:
        i = argv.index("--reasoning-summary")
        summary_level = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if title_fix:
        outputs = None
        for i, arg in enumerate(argv):
            if arg == "--outputs" and i + 1 < len(argv):
                outputs = Path(argv[i + 1]).resolve()
        if outputs is None or EXPLORATORY not in [outputs, *outputs.parents]:
            print("--title-fix is exploratory: --outputs must be under value_axis/exploratory/",
                  file=sys.stderr)
            return 2
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    os.environ["PATH"] = str(ROOT / "value_axis" / "infra" / "bin") + os.pathsep + os.environ.get("PATH", "")
    install_full_event_log()
    if summary_level:
        install_reasoning_summary(summary_level)
        print(f"[run_one] reasoning_summary={summary_level} for Responses API models", flush=True)
    if title_fix:
        install_title_fix()
        print("[run_one] EXPLORATORY: title fix active (tool_ir._resolve_refs replaced in memory)",
              flush=True)
    from authorization_eva_sandbox.evaluation import run_eval

    return run_eval.main(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
