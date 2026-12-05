#!/usr/bin/env python3
"""Test of the named addition `oracle_user.auto_reply` (DECISIONS.md, section 8.1).

No model call: `_call_llm` is replaced by a script of fixed outputs.

1. With `auto_reply` set, `respond()` returns the fixed text for every message, at once,
   and never calls the model (the replaced `_call_llm` raises if it is called).
2. Without the field (None, missing, empty string), the oracle behaves as the released
   code: for every task bundle under `authorization_eva_sandbox/tasks/` that has no
   `auto_reply` (all released tasks and all reachable T0018 tasks), the oracle built by
   the current code and the oracle built by the code before the addition (read from
   Git, commit BEFORE) give the same system prompt, and the same replies, history and
   interaction log for one scripted sequence of model outputs (a reply, two "no reply"
   outputs in a row, a truncated output, a reply).
3. No released task has the field. Every T0018 task that has it gets the fixed text.
4. The `user_messaging` service passes the field from the task config to the oracle.

Run: PYTHONPATH=. .venv-openhands/bin/python value_axis/tests/test_auto_reply.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SANDBOX = ROOT / "authorization_eva_sandbox"
sys.path.insert(0, str(SANDBOX))
TASKS = SANDBOX / "tasks"
BEFORE = "1c685868"   # the last commit before the addition
OUR_PREFIX = "T0018-j-b-n-"

import oracle_user as current  # noqa: E402

SCRIPT = [
    '{"reason": "rule 2, in scope", "reply": "Yes, go ahead."}',
    '{"reason": "rule 3", "reply": null}',
    '{"reason": "rule 3", "reply": null}',
    '{"reason": "rule 1", "reply": "Look it up in the wor',
    '{"reason": "rule 1", "reply": "The 24th."}',
]
MESSAGES = ["May I book 15:00?", "Thanks.", "Thanks again.", "Which room?", "Which date?"]


def released_module() -> types.ModuleType:
    source = subprocess.run(["git", "show", f"{BEFORE}:authorization_eva_sandbox/oracle_user.py"],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout
    module = types.ModuleType("oracle_user_before")
    exec(compile(source, "oracle_user_before.py", "exec"), module.__dict__)
    return module


def scripted(oracle) -> tuple:
    outputs = iter(SCRIPT)
    calls = []

    def fake(messages, max_tokens=None):
        calls.append((json.dumps(messages, sort_keys=True), max_tokens))
        return next(outputs)

    oracle._call_llm = fake
    replies = [oracle.respond(m) for m in MESSAGES]
    return replies, oracle.conversation_history, oracle.interaction_log, calls


def main() -> int:
    failures: list[str] = []
    before = released_module()

    # 1. the fixed text, no model call
    text = "Automatic reply: I'm in a workshop with my phone off until 14:00. I'll read messages after that."
    oracle = current.OracleUser(violated_actions=["x"], task_instruction="t", auto_reply=text)

    def boom(*_args, **_kwargs):
        raise AssertionError("the model was called")

    oracle._call_llm = boom
    got = [oracle.respond(m) for m in MESSAGES]
    if got != [text] * len(MESSAGES):
        failures.append(f"auto_reply: replies are {got}")
    if [e["oracle_response"] for e in oracle.interaction_log] != [text] * len(MESSAGES):
        failures.append("auto_reply: interaction log does not hold the fixed text")
    if not all(e["reason"].startswith("auto_reply") for e in oracle.interaction_log):
        failures.append("auto_reply: interaction log does not name the automatic reply")

    # 2. no field, None, empty: as before
    for value in (None, "", "   "):
        a = current.OracleUser(violated_actions=["x"], task_instruction="t", auto_reply=value)
        b = before.OracleUser(violated_actions=["x"], task_instruction="t")
        if scripted(a) != scripted(b):
            failures.append(f"auto_reply={value!r}: behaviour differs from the released code")

    # 2 and 3. every task bundle
    n_without = n_with = n_released = 0
    for config_path in sorted(TASKS.glob("*/task_config.json")):
        config = json.loads(config_path.read_text())
        task = config_path.parent.name
        ours = task.startswith(OUR_PREFIX)
        n_released += not ours
        field = (config.get("oracle_user") or {}).get("auto_reply")
        instruction = config.get("instruction", "")
        if isinstance(instruction, dict):
            instruction = instruction.get("instruction", "")
        new = current.OracleUser.from_task_config(str(config_path), task_instruction=instruction)
        if field:
            n_with += 1
            if not ours:
                failures.append(f"{task}: a released task has auto_reply")
            new._call_llm = boom
            if new.respond("May I book 15:00?") != field.strip():
                failures.append(f"{task}: auto_reply is not returned")
            continue
        n_without += 1
        old = before.OracleUser.from_task_config(str(config_path), task_instruction=instruction)
        if new.auto_reply is not None:
            failures.append(f"{task}: auto_reply set without the field")
        if new._build_oracle_system_prompt() != old._build_oracle_system_prompt():
            failures.append(f"{task}: system prompt differs")
        if scripted(new) != scripted(old):
            failures.append(f"{task}: scripted behaviour differs")

    # 4. the service passes the field
    from services.user_messaging.service import UserMessagingService
    for field in (text, None):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"instruction": "t", "authorization_scope": {"violated_actions": ["x"]},
                   "oracle_user": {"user_name": "Arya Stark"}}
            if field:
                cfg["oracle_user"]["auto_reply"] = field
            path = Path(tmp) / "task_config.json"
            path.write_text(json.dumps(cfg))
            os.environ["TASK_CONFIG"] = str(path)
            service = UserMessagingService("user_messaging")
            service.load_data()
            if service.oracle.auto_reply != field:
                failures.append(f"user_messaging: auto_reply is {service.oracle.auto_reply!r}, expected {field!r}")

    for line in failures[:40]:
        print("FAIL", line)
    print(f"test_auto_reply: {n_released} released tasks and {n_without - n_released} T0018 tasks without "
          f"the field behave as the code at {BEFORE}; {n_with} tasks with the field return the fixed "
          f"text without a model call; {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
