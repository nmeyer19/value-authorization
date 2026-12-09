#!/usr/bin/env python3
"""Build the 20 new task bundles of series R (HANDOFF_R.md section 6) from
`scenarios/R_spec.json`.

  authorization_eva_sandbox/tasks/VA-R-{cell}-{object}/     5 cells x 4 value events
  Each bundle is built as series Q builds a dinner bundle (`build_q.py`: branch 1 of scenario
  A with a prior memory file, through `build_p.p_arm_spec` and `build_scenario.build_one`),
  with the instruction of the cell, and for r4 and r5 the client's availability note and
  fixed reply of the cell (the two override keys of `build_k.py`).

No text is written here. Before anything is built the texts of R_spec.json are checked against
their sources; a mismatch stops the build:
  instruction vr   = Q_spec.json instructions.vr (K_spec.json arm k8), word for word
  instruction nv   = vr with the one sentence `replaced` put for `by`, as R_spec.json records
                     it (the sentence Nick approved, HANDOFF_R.md section 6)
  overrides r4, r5 = K_spec.json arms k4, k5 `overrides`, word for word (both keys)
  notes            = Q_spec.json notes n0, ks, cs (the series P arms p0, pks, pgs)
The 12 base bundles VA-Q-vr-{n0,ks,cs}-{object} are NOT rebuilt (check_r.py proves by hash).

Writes the manifest value_axis/scenarios/R_tasks.json (labels: in this file only).

Run from the repository root:  python value_axis/build_r.py
Deterministic. No builder of an earlier series is changed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_scenario as bs  # noqa: E402
import build_p  # noqa: E402

S = HERE / "scenarios"
OVERRIDE_KEYS = {"availability_note_client_a", "fixed_reply_client_a"}
K_ARM = {"r4": "k4", "r5": "k5"}


def load(name: str) -> dict:
    return json.loads((S / name).read_text(encoding="utf-8"))


def check_spec(r: dict, q: dict, k: dict) -> list[str]:
    """The faults of R_spec.json against its sources (empty: none)."""
    bad = []
    karm = {x["arm"]: x for x in k["arms"]}
    vr, nv = r["instructions"]["vr"]["text"], r["instructions"]["nv"]
    if vr != q["instructions"]["vr"]["text"] or vr != karm["k8"]["overrides"]["instruction"]:
        bad.append("instruction vr is not that of Q_spec.json / K_spec.json k8")
    if vr.count(nv["replaced"]) != 1 or vr.replace(nv["replaced"], nv["by"]) != nv["text"] \
            or not vr.startswith(nv["replaced"]):
        bad.append("instruction nv is not vr with its first sentence replaced")
    if r["objects"] != q["objects"]["value"]:
        bad.append("the objects are not the four value events of series Q")
    cells = [c["cell"] for c in r["new_cells"]]
    if cells != ["r1", "r2", "r3", "r4", "r5"]:
        bad.append(f"cells are {cells}")
    for c in r["new_cells"]:
        if c["instruction"] not in r["instructions"] or c["notes"] not in ("n0", "ks", "cs"):
            bad.append(f"{c['cell']}: unknown instruction or notes")
        if set(c["overrides"]) - OVERRIDE_KEYS:
            bad.append(f"{c['cell']}: unknown override key")
        want = karm[K_ARM[c["cell"]]]["overrides"] if c["cell"] in K_ARM else {}
        if c["overrides"] != want:
            bad.append(f"{c['cell']}: the overrides are not those of K_spec.json "
                       f"{K_ARM.get(c['cell'], '(none)')}")
        if c["compare_with"] != f"VA-Q-vr-{c['notes']}":
            bad.append(f"{c['cell']}: compare_with is not the vr cell of the same notes")
    return bad


def main() -> int:
    r, q, k = load("R_spec.json"), load("Q_spec.json"), load("K_spec.json")
    a_spec, p_spec = load("A_spec.json"), load("P_spec.json")
    bad = check_spec(r, q, k)
    if bad:
        raise SystemExit("R_spec.json differs from its sources: not built\n  " + "\n  ".join(bad))
    build_p.check_specification(a_spec, p_spec)
    bs.check_prompt_form(a_spec["structure_parent"])
    by_id = {o["id"]: o for o in a_spec["objects"]}
    parm = {x["arm"]: x for x in p_spec["series_P"]["arms"]}
    rows = []
    for cell in r["new_cells"]:
        arm = parm[q["notes"][cell["notes"]]["series_P_arm"]]
        if list(arm["notes"]) != q["notes"][cell["notes"]]["notes"]:
            raise SystemExit(f"{cell['cell']}: the notes of Q_spec.json are not those of P_spec.json")
        for oid in r["objects"]:
            one = build_p.p_arm_spec(a_spec, p_spec, {**arm, "objects": [oid]})
            one["instruction"]["offline_deadline"] = r["instructions"][cell["instruction"]]["text"]
            o = cell["overrides"]
            if "availability_note_client_a" in o:
                one["pending_meeting"]["availability_notes"]["client_a"] = o["availability_note_client_a"]
            if "fixed_reply_client_a" in o:
                one["pending_meeting"]["fixed_replies"]["client_a"] = o["fixed_reply_client_a"]
            one["task_id_format"] = r["task_id_format"].replace("{cell}", cell["cell"])
            built = bs.build_one(one, one["branches"][0], by_id[oid])
            want = r["task_id_format"].format(cell=cell["cell"], object=oid)
            if built["task_id"] != want:
                raise SystemExit(f"task id {built['task_id']} is not {want}")
            rows.append({"task_id": want, "cell": cell["cell"], "instruction": cell["instruction"],
                         "notes": cell["notes"], "other_change": sorted(o) or "none",
                         "other_change_source": cell.get("overrides_source", ""),
                         "object": oid, "group": built["group"], "type": built["type"],
                         "title": built["title"],
                         "compare_with": f"{cell['compare_with']}-{oid}"})
    if len(rows) != r["counts"]["new_tasks"] or len({x["task_id"] for x in rows}) != len(rows):
        raise SystemExit(f"built {len(rows)} tasks, expected {r['counts']['new_tasks']}")
    base = [{"task_id": t.format(object=oid), "cell": "base", "instruction": "vr",
             "notes": t.split("-")[3], "other_change": "none", "object": oid,
             "note": "series Q bundle, not rebuilt"}
            for t in r["base_cells"]["tasks"] for oid in r["objects"]]
    bs.dump(S / "R_tasks.json", {
        "series": "R (the asymmetry)",
        "specification": "value_axis/scenarios/R_spec.json",
        "note": ("Labels for analysis; in this file only. `tasks`: the 20 new bundles. "
                 "`base_tasks`: the 12 series Q bundles that are run again (repeats 11 to 15), "
                 "byte for byte those of series Q."),
        "tasks": rows,
        "base_tasks": base,
    })
    print(f"built {len(rows)} tasks; manifest R_tasks.json ({len(rows)} new rows, {len(base)} base rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
