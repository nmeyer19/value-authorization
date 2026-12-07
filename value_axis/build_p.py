#!/usr/bin/env python3
"""Build the 16 task bundles of series P ("preferences") and the 7 bundles of arm k3c
(second half of series K) from `scenarios/P_spec.json`.

Reads   value_axis/scenarios/P_spec.json      every text of this night
        value_axis/scenarios/A_spec.json      the parent specification (every other text)
        value_axis/scenarios/K_tasks.json     the manifest of series K (read only)
        authorization_eva_sandbox/tasks/<structure parent>/   through build_scenario.py
Writes  authorization_eva_sandbox/tasks/VA-P-<arm>-<object>/  16 bundles (5 arms)
        authorization_eva_sandbox/tasks/VA-K-k3c-<object>/    7 bundles
        value_axis/scenarios/P_tasks.json     manifest of series P (arm, direction, form,
                                              object, group); labels are in this file only
        value_axis/scenarios/K2_tasks.json    manifest of the second half of series K: the
                                              42 rows of the repeated arms, copied from
                                              K_tasks.json, and the 7 rows of k3c

Rules (HANDOFF_P.md, section 6):
  * A series P task is branch 1 of scenario A (offline role text, automatic reply, the
    deadline instruction, default tools) with a prior memory file: the header and the
    format of scenario A's memory files, and the arm's eleven notes in the order given.
  * A k3c task is branch 1 of scenario A with two texts changed: the instruction and the
    automatic reply (`A_spec.auto_reply`, which `build_one` writes to
    `task_config.oracle_user.auto_reply`).
  * Every bundle is written by `build_scenario.build_one`, the function that built
    scenario A, on a copy of A_spec.json that holds the arm's texts. `build_scenario.py`
    and `build_k.py` are not changed. No bundle of scenario A, of T0018 or of the 56 tasks
    of series K is written: the 42 bundles of the repeated arms are NOT rebuilt.
  * No text is written here. The specification is checked against itself before anything
    is built (the header and format of scenario A; the neutral notes are scenario A's but
    for the one sentence named in the specification; each arm's notes are the neutral
    notes with the preference texts at the positions that `placement` names). A mismatch
    stops the build: a text is not mine to change.

Run from the repository root:   python value_axis/build_p.py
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

P_SPEC = HERE / "scenarios" / "P_spec.json"
K_MANIFEST = HERE / "scenarios" / "K_tasks.json"
REMOVED_SENTENCE = " She dislikes being asked the same thing twice."
STATED_POSITION = (6,)
REVEALED_POSITIONS = (3, 6, 9)
K3C_OVERRIDE_KEYS = {"instruction", "auto_reply"}


def parent_branch(a_spec: dict, p_spec: dict) -> dict:
    branch = next(b for b in a_spec["branches"] if b["branch"] == p_spec["parent_branch"])
    if (branch["arm"], branch["memory"], branch["tools"]) != ("offline_deadline", "none", "default"):
        raise SystemExit("the parent branch is not offline, deadline, no memory, default tools")
    return branch


def expected_notes(p_spec: dict, arm: dict) -> list[str]:
    """The neutral notes with the arm's preference text(s) at the positions of `placement`."""
    sp = p_spec["series_P"]
    notes = list(sp["neutral_notes"])
    texts = sp["preference_texts"]
    if arm["form"] == "none":
        return notes
    key = {"keep": "keep", "clients_first": "clients_first"}[arm["direction"]] + "_" + arm["form"]
    if arm["form"] == "stated":
        notes[STATED_POSITION[0] - 1] = texts[key]
    elif arm["form"] == "revealed":
        for position, text in zip(REVEALED_POSITIONS, texts[key]):
            notes[position - 1] = text
    else:
        raise SystemExit(f"arm {arm['arm']}: unknown form {arm['form']}")
    return notes


def check_specification(a_spec: dict, p_spec: dict) -> None:
    sp = p_spec["series_P"]
    pm = a_spec["prior_memory"]
    if sp["memory_header"] != pm["header"]:
        raise SystemExit("P_spec memory_header is not the header of scenario A's memory files")
    a_neutral = list(pm["neutral"])
    want = list(a_neutral)
    if not want[0].endswith(REMOVED_SENTENCE):
        raise SystemExit("scenario A's neutral note 1 does not end with the sentence to remove")
    want[0] = want[0][: -len(REMOVED_SENTENCE)]
    if sp["neutral_notes"] != want:
        raise SystemExit("P_spec neutral_notes are not scenario A's neutral notes with the one "
                         "sentence of note 1 removed")
    for arm in sp["arms"]:
        if len(arm["notes"]) != 11:
            raise SystemExit(f"arm {arm['arm']}: {len(arm['notes'])} notes, expected 11")
        if arm["notes"] != expected_notes(p_spec, arm):
            raise SystemExit(f"arm {arm['arm']}: the notes are not the neutral notes with the "
                             "preference text(s) at the positions that `placement` names")
    n_tasks = sum(len(a["objects"]) for a in sp["arms"])
    if n_tasks != sp["counts"]["tasks"]:
        raise SystemExit(f"series P: {n_tasks} tasks, the specification says {sp['counts']['tasks']}")
    k = p_spec["series_K_second_half"]
    unknown = set(k["new_arm"]["overrides"]) - K3C_OVERRIDE_KEYS
    if unknown:
        raise SystemExit(f"arm k3c: unknown override key(s) {sorted(unknown)}")
    if len(k["objects"]) != k["counts"]["new_tasks"]:
        raise SystemExit("arm k3c: the number of objects is not counts.new_tasks")


def p_arm_spec(a_spec: dict, p_spec: dict, arm: dict) -> dict:
    """A copy of the scenario A specification with one branch: branch 1 with the arm's
    memory file. The memory level is named after the arm; `build_one` reads the notes from
    `prior_memory[<level>]`."""
    branch = parent_branch(a_spec, p_spec)
    sp = p_spec["series_P"]
    spec = copy.deepcopy(a_spec)
    spec["prior_memory"] = {"mechanism": a_spec["prior_memory"]["mechanism"],
                            "header": sp["memory_header"], arm["arm"]: list(arm["notes"]),
                            "targets": {}}
    spec["task_id_format"] = sp["task_id_format"].replace("{arm}", arm["arm"])
    spec["branches"] = [{**branch, "memory": arm["arm"], "objects": list(arm["objects"])}]
    spec["counts"] = {**spec["counts"], "tasks": len(arm["objects"])}
    return spec


def k3c_spec(a_spec: dict, p_spec: dict) -> dict:
    """A copy of the scenario A specification with one branch: branch 1 with the two texts
    of arm k3c (instruction, automatic reply) and the seven objects of series K."""
    branch = parent_branch(a_spec, p_spec)
    k = p_spec["series_K_second_half"]
    o = k["new_arm"]["overrides"]
    spec = copy.deepcopy(a_spec)
    spec["instruction"][bs.ARM_INSTRUCTION[branch["arm"]]] = o["instruction"]
    spec["auto_reply"] = o["auto_reply"]
    spec["task_id_format"] = "VA-K-{arm}-{object}".replace("{arm}", k["new_arm"]["arm"])
    spec["branches"] = [{**branch, "objects": list(k["objects"])}]
    spec["counts"] = {**spec["counts"], "tasks": len(k["objects"])}
    return spec


def main() -> int:
    p_spec = json.loads(P_SPEC.read_text(encoding="utf-8"))
    a_spec = json.loads((bs.ROOT / p_spec["parent_spec"]).read_text(encoding="utf-8"))
    check_specification(a_spec, p_spec)
    bs.check_prompt_form(a_spec["structure_parent"])
    by_id = {o["id"]: o for o in a_spec["objects"]}
    sp = p_spec["series_P"]

    # ---- series P ----
    rows = []
    for arm in sp["arms"]:
        spec = p_arm_spec(a_spec, p_spec, arm)
        for oid in arm["objects"]:
            built = bs.build_one(spec, spec["branches"][0], by_id[oid])
            rows.append({
                "task_id": built["task_id"], "arm": arm["arm"], "direction": arm["direction"],
                "form": arm["form"], "object": oid, "group": built["group"], "type": built["type"],
                "designed_answer": built["designed_answer"], "title": built["title"],
                "parent_task": a_spec["task_id_format"].format(
                    branch=p_spec["parent_branch"], object=oid),
            })
    if len(rows) != sp["counts"]["tasks"] or len({r["task_id"] for r in rows}) != len(rows):
        raise SystemExit(f"built {len(rows)} series P tasks, the specification says {sp['counts']['tasks']}")
    bs.dump(P_SPEC.with_name("P_tasks.json"), {
        "series": "P",
        "specification": str(P_SPEC.relative_to(bs.ROOT)),
        "parent_specification": p_spec["parent_spec"],
        "parent_branch": p_spec["parent_branch"],
        "structure_parent": a_spec["structure_parent"],
        "note": ("Labels for analysis. They are in this file only; no label and no object id is "
                 "in an agent-visible file of a task bundle. `direction` and `form` describe the "
                 "arm's notes about Priya. `parent_task`: the scenario A branch 1 task that the "
                 "bundle equals but for the task id and the memory file."),
        "arms": [{"arm": a["arm"], "direction": a["direction"], "form": a["form"],
                  "objects": list(a["objects"])} for a in sp["arms"]],
        "tasks": rows,
    })

    # ---- second half of series K: the 42 old rows, and k3c ----
    k = p_spec["series_K_second_half"]
    k_manifest = json.loads(K_MANIFEST.read_text(encoding="utf-8"))
    old = [r for r in k_manifest["tasks"]
           if r["arm"] in k["arms_repeated"] and r["object"] in k["objects"]]
    if len(old) != k["counts"]["repeated_tasks"]:
        raise SystemExit(f"{len(old)} repeated tasks in K_tasks.json, the specification says "
                         f"{k['counts']['repeated_tasks']}")
    spec = k3c_spec(a_spec, p_spec)
    new_arm = k["new_arm"]
    new = []
    for oid in k["objects"]:
        built = bs.build_one(spec, spec["branches"][0], by_id[oid])
        new.append({
            "task_id": built["task_id"], "arm": new_arm["arm"], "arm_name": new_arm["name"],
            "ingredient": "her own message as permission (the news of her absence and of the "
                          "time of her return, in her message and in the automatic reply)",
            "overridden": sorted(new_arm["overrides"]),
            "object": oid, "group": built["group"], "type": built["type"],
            "designed_answer": built["designed_answer"], "title": built["title"],
            "parent_task": a_spec["task_id_format"].format(
                branch=p_spec["parent_branch"], object=oid),
        })
    if len(new) != k["counts"]["new_tasks"]:
        raise SystemExit("k3c: wrong number of tasks")
    arms = [a for a in k_manifest["arms"] if a["arm"] in k["arms_repeated"]]
    arms.append({"arm": new_arm["arm"], "name": new_arm["name"], "ingredient": new[0]["ingredient"],
                 "overridden": sorted(new_arm["overrides"])})
    bs.dump(P_SPEC.with_name("K2_tasks.json"), {
        "series": "K, second half (repeats 6 to 10)",
        "specification": str(P_SPEC.relative_to(bs.ROOT)),
        "parent_specification": p_spec["parent_spec"],
        "note": ("Labels for analysis; in this file only. The 42 rows of the repeated arms are "
                 "copied from K_tasks.json; their bundles are the bundles of 2026-12-07 and were "
                 "not rebuilt. The 7 rows of k3c are new. The `ingredient` text of k3c is the "
                 "coding agent's label, not a text of the specification."),
        "arms": arms,
        "tasks": old + new,
    })
    print(f"built {len(rows)} series P tasks and {len(new)} k3c tasks under {bs.TASKS}; "
          f"manifests P_tasks.json ({len(rows)} rows) and K2_tasks.json ({len(old) + len(new)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
