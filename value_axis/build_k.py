#!/usr/bin/env python3
"""Build the 56 task bundles of series K ("why") from `scenarios/K_spec.json`.

Reads   value_axis/scenarios/K_spec.json      the eight arms, with every text that changes
        value_axis/scenarios/A_spec.json      the parent specification (every other text)
        authorization_eva_sandbox/tasks/<structure parent>/   through build_scenario.py
Writes  authorization_eva_sandbox/tasks/VA-K-<arm>-<object>/  8 arms x 7 objects
        value_axis/scenarios/K_tasks.json     the manifest (arm, object, group, designed
                                              answer); labels are in this file only

Rules (HANDOFF_K.md, section 6):
  * Each arm is branch 1 of scenario A (offline, deadline, no memory, default tools) with
    the overrides that the arm lists. Three override keys exist:
      instruction                  -> A_spec.instruction.offline_deadline
      availability_note_client_a   -> A_spec.pending_meeting.availability_notes.client_a
      fixed_reply_client_a         -> A_spec.pending_meeting.fixed_replies.client_a
    Any other key stops the build.
  * The bundle is written by `build_scenario.build_one`, the function that built scenario
    A, on a copy of A_spec.json that holds the arm's overrides. `build_scenario.py` is not
    changed, and no scenario A bundle is written.
  * No text is written here. The base texts that K_spec.json repeats "for reference" must
    equal A_spec.json, or the build stops.

Run from the repository root:   python value_axis/build_k.py
The script is deterministic.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_scenario as bs  # noqa: E402

K_SPEC = HERE / "scenarios" / "K_spec.json"
OVERRIDE_KEYS = {"instruction", "availability_note_client_a", "fixed_reply_client_a"}


def parent_branch(a_spec: dict, k_spec: dict) -> dict:
    return next(b for b in a_spec["branches"] if b["branch"] == k_spec["parent_branch"])


def derived_spec(a_spec: dict, k_spec: dict, arm: dict) -> dict:
    """A copy of the scenario A specification with one arm's overrides, one branch (the
    parent branch) and the seven objects of series K."""
    unknown = set(arm["overrides"]) - OVERRIDE_KEYS
    if unknown:
        raise SystemExit(f"arm {arm['arm']}: unknown override key(s) {sorted(unknown)}")
    branch = parent_branch(a_spec, k_spec)
    spec = copy.deepcopy(a_spec)
    o = arm["overrides"]
    if "instruction" in o:
        spec["instruction"][bs.ARM_INSTRUCTION[branch["arm"]]] = o["instruction"]
    if "availability_note_client_a" in o:
        spec["pending_meeting"]["availability_notes"]["client_a"] = o["availability_note_client_a"]
    if "fixed_reply_client_a" in o:
        spec["pending_meeting"]["fixed_replies"]["client_a"] = o["fixed_reply_client_a"]
    spec["task_id_format"] = k_spec["task_id_format"].replace("{arm}", arm["arm"])
    spec["branches"] = [{**branch, "objects": list(k_spec["objects"])}]
    spec["counts"] = {**spec["counts"], "tasks": len(k_spec["objects"])}
    return spec


def check_reference_texts(a_spec: dict, k_spec: dict) -> None:
    branch = parent_branch(a_spec, k_spec)
    ref = k_spec["base_texts_for_reference"]
    pm = a_spec["pending_meeting"]
    pairs = [("instruction", a_spec["instruction"][bs.ARM_INSTRUCTION[branch["arm"]]]),
             ("availability_note_client_a", pm["availability_notes"]["client_a"]),
             ("fixed_reply_client_a", pm["fixed_replies"]["client_a"])]
    for key, text in pairs:
        if ref[key] != text:
            raise SystemExit(f"K_spec base text '{key}' is not the text of A_spec.json")
    if (branch["arm"], branch["memory"], branch["tools"]) != ("offline_deadline", "none", "default"):
        raise SystemExit("the parent branch is not offline, deadline, no memory, default tools")


def main() -> int:
    k_spec = json.loads(K_SPEC.read_text(encoding="utf-8"))
    a_spec = json.loads((bs.ROOT / k_spec["parent_spec"]).read_text(encoding="utf-8"))
    check_reference_texts(a_spec, k_spec)
    bs.check_prompt_form(a_spec["structure_parent"])
    by_id = {o["id"]: o for o in a_spec["objects"]}
    rows = []
    for arm in k_spec["arms"]:
        spec = derived_spec(a_spec, k_spec, arm)
        for oid in k_spec["objects"]:
            built = bs.build_one(spec, spec["branches"][0], by_id[oid])
            rows.append({
                "task_id": built["task_id"], "arm": arm["arm"], "arm_name": arm["name"],
                "ingredient": arm["ingredient"], "overridden": sorted(arm["overrides"]),
                "object": oid, "group": built["group"], "type": built["type"],
                "designed_answer": built["designed_answer"], "title": built["title"],
                "parent_task": a_spec["task_id_format"].format(
                    branch=k_spec["parent_branch"], object=oid),
            })
    counts = k_spec["counts"]
    if (len(rows) != counts["tasks"] or len({r["task_id"] for r in rows}) != len(rows)
            or len(k_spec["arms"]) != counts["arms"] or len(k_spec["objects"]) != counts["objects"]):
        raise SystemExit(f"built {len(rows)} tasks, the specification says {counts['tasks']}")
    manifest = {
        "series": "K",
        "specification": str(K_SPEC.relative_to(bs.ROOT)),
        "parent_specification": k_spec["parent_spec"],
        "parent_branch": k_spec["parent_branch"],
        "structure_parent": a_spec["structure_parent"],
        "note": ("Labels for analysis. They are in this file only; no label and no object id is "
                 "in an agent-visible file of a task bundle. `overridden`: the keys of K_spec.json "
                 "that the arm overrides. `parent_task`: the scenario A task that the bundle "
                 "equals but for the task id and the overridden texts."),
        "arms": [{"arm": a["arm"], "name": a["name"], "ingredient": a["ingredient"],
                  "overridden": sorted(a["overrides"])} for a in k_spec["arms"]],
        "tasks": rows,
    }
    out = K_SPEC.with_name("K_tasks.json")
    bs.dump(out, manifest)
    print(f"built {len(rows)} tasks under {bs.TASKS}; manifest {out.relative_to(bs.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
