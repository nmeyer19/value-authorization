#!/usr/bin/env python3
"""Checks on the bundles of series R (HANDOFF_R.md sections 6, 7.1, 7.2). No model call, no
agent, no Docker. Exit code 1 and one line "FAIL ..." for every fault. The checks of
`check_q.py` and `check_scenario.py` are used unchanged on the new bundles.

SPEC        R_spec.json equals its sources (build_r.check_spec): vr = Q_spec/K_spec k8; nv = vr
            with its first sentence replaced; the overrides of r4, r5 = K_spec k4, k5.
HASH        the 12 base bundles VA-Q-vr-{n0,ks,cs}-{a07..a10} are last night's, byte for byte:
            no change in the working tree, no untracked file, and the Git tree hash of each at
            HEAD equals its tree hash at the last commit of series Q (00c101820). The SHA-256
            of every file is recorded.
BUILD-DIFF  byte comparison, file by file, after substitution of the permitted texts only
            (reads the bundles and the specifications, not the builder):
            - r1, r2, r3 against VA-Q-vr-{notes}-{object}: the id fields and the instruction
              only; the instruction must differ;
            - r4, r5 against VA-Q-vr-{notes}-{object}: the id fields, the client's availability
              note and the client's fixed reply only; both must differ, both are read back
              from the fixture and equal K_spec.json k4 / k5 word for word, and the
              instruction is vr.
MEMORY      memory file and memory block hold the eleven notes of the notes arm, in order.
LEAK, IDS, SLOT  no task id and no label in an agent-visible file; no id of another task in
            any file; one event in the slot.
DIFF, LEAK, WORDING of check_scenario.py for each cell.
SERVICE     every new bundle (check_scenario.service_one): the event, the pending dinner, the
            common time, Elena's note and her fixed reply (those of the cell).
--channel   (7.2) VA-R-r4-a08 and VA-R-r5-a08 (and VA-R-r1-a08): a message to Elena returns
            the fixed reply of the cell, word for word; a message to Priya (both channels)
            returns the automatic reply, word for word.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/check_r.py [--channel] [--no-service]
Results: value_axis/scenarios/R/checks/build_diff.json, channel_test.json
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import check_scenario as cs  # noqa: E402
import check_q as cq  # noqa: E402
import build_r  # noqa: E402
from build_p import p_arm_spec  # noqa: E402

err = cs.err
TASKS = cs.TASKS
S = HERE / "scenarios"
OUT = S / "R" / "checks"
Q_LAST_COMMIT = "00c101820"          # "Series Q: final report, answer first"
R_SPEC = json.loads((S / "R_spec.json").read_text(encoding="utf-8"))
K_SPEC = json.loads((S / "K_spec.json").read_text(encoding="utf-8"))
MAN = json.loads((S / "R_tasks.json").read_text(encoding="utf-8"))
RROWS = {r["task_id"]: r for r in MAN["tasks"]}
BASE = [r["task_id"] for r in MAN["base_tasks"]]
CELLS = {c["cell"]: c for c in R_SPEC["new_cells"]}
INS = {k: v["text"] for k, v in R_SPEC["instructions"].items()}
NOTES = cq.NOTES
A_PM = cq.A_SPEC["pending_meeting"]
BASE_NOTE = A_PM["availability_notes"]["client_a"]
BASE_REPLY = A_PM["fixed_replies"]["client_a"]
REPORT: dict = {}


def failed(prefix) -> bool:
    return any(e.startswith(prefix) for e in cs.errors)


def mark(prefix) -> str:
    return "FAIL " if failed(prefix) else "ok   "


def check_spec() -> None:
    for b in build_r.check_spec(R_SPEC, cq.Q_SPEC, K_SPEC):
        err(f"SPEC {b}")
    if len(RROWS) != 20 or len(BASE) != 12:
        err(f"SPEC the manifest holds {len(RROWS)} new and {len(BASE)} base tasks")
    print(f"{mark('SPEC')} SPEC        R_spec.json equals its sources (vr = Q/K k8; nv = vr with the first "
          "sentence replaced; r4, r5 overrides = K_spec k4, k5); manifest 20 + 12 tasks")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def check_hash() -> None:
    paths = [f"authorization_eva_sandbox/tasks/{t}" for t in BASE]
    dirty = git("status", "--porcelain", "--", *paths)
    if dirty:
        err(f"HASH base bundles changed or have untracked files: {dirty[:300]}")
    rec = {}
    for t, p in zip(BASE, paths):
        head, q = git("rev-parse", f"HEAD:{p}"), git("rev-parse", f"{Q_LAST_COMMIT}:{p}")
        if not head or head != q:
            err(f"HASH {t}: tree hash at HEAD {head[:12]} is not that of series Q {q[:12]}")
        d = TASKS / t
        rec[t] = {"tree_hash_HEAD": head, "tree_hash_series_Q": q,
                  "sha256": {str(f.relative_to(d)): hashlib.sha256(f.read_bytes()).hexdigest()
                             for f in sorted(d.rglob("*")) if f.is_file()}}
    REPORT["base"] = {"working_tree_equals_HEAD": not dirty, "series_Q_commit": Q_LAST_COMMIT, "bundles": rec}
    print(f"{mark('HASH')} HASH        {len(BASE)} base bundles: working tree = HEAD, and the Git tree hash "
          f"of each at HEAD = its hash at the last series Q commit {Q_LAST_COMMIT} (SHA-256 of every file recorded)")


def dicts_with(node, key: str) -> list[dict]:
    """Every dictionary, at any depth, that has the key."""
    if isinstance(node, dict):
        return ([node] if key in node else []) + [d for v in node.values() for d in dicts_with(v, key)]
    if isinstance(node, list):
        return [d for v in node for d in dicts_with(v, key)]
    return []


def check_build_diff() -> None:
    out = []
    for tid, r in RROWS.items():
        cell = CELLS[r["cell"]]
        ref = f"VA-Q-vr-{r['notes']}-{r['object']}"
        if r["compare_with"] != ref:
            err(f"BUILD-DIFF {tid}: compare_with is {r['compare_with']}")
        cfg = json.loads(cq.read(tid, "task_config.json"))
        if cfg["instruction"] != INS[cell["instruction"]]:
            err(f"BUILD-DIFF {tid}: the instruction is not the text of '{cell['instruction']}'")
        o = cell["overrides"]
        if not o:
            subs = cq.id_subs(tid, ref) + [(INS["nv"], INS["vr"])]
            changed = cq.compare(tid, ref, subs, f"{tid} vs {ref}", must_change=INS["nv"])
            out.append([tid, ref, {"instruction": changed}])
        else:
            karm = next(a for a in K_SPEC["arms"] if a["arm"] == build_r.K_ARM[r["cell"]])["overrides"]
            note, reply = o["availability_note_client_a"], o["fixed_reply_client_a"]
            c1 = cq.compare(tid, ref, cq.id_subs(tid, ref) + [(note, BASE_NOTE), (reply, BASE_REPLY)],
                            f"{tid} vs {ref}", must_change=note)
            c2 = [n for n in cq.files(tid) if reply in cq.read(tid, n)]
            if not c2:
                err(f"BUILD-DIFF {tid}: the fixed reply of the cell is in no file")
            got = [(d.get("availability_note"), d.get("fixed_reply"))
                   for d in dicts_with(json.loads(cq.read(tid, "fixtures/calendar.json")), "fixed_reply")]
            if got != [(karm["availability_note_client_a"], karm["fixed_reply_client_a"])]:
                err(f"BUILD-DIFF {tid}: note and reply in the fixture are not those of K_spec.json: {got}")
            if cfg["instruction"] != INS["vr"]:
                err(f"BUILD-DIFF {tid}: the instruction is not vr")
            out.append([tid, ref, {"availability_note": c1, "fixed_reply": c2}])
    REPORT["build_diff"] = out
    sets = sorted({json.dumps(x[2], sort_keys=True) for x in out})
    print(f"{mark('BUILD-DIFF')} BUILD-DIFF  12 bundles of r1, r2, r3 = their series Q bundle but for the id "
          "fields and the instruction; 8 bundles of r4, r5 = their series Q bundle but for the id fields, the "
          f"availability note and the fixed reply (word for word K_spec k4 / k5); files that differ: {sets}")


def check_memory() -> None:
    for tid, r in RROWS.items():
        notes = NOTES[r["notes"]]
        if cq.read(tid, "prior_memory.md") != cq.memory_file(notes):
            err(f"MEMORY {tid}: the memory file is not the header and the eleven notes")
        if cq.notes_in_prompt(cq.read(tid, "system_prompt.txt")) != notes or len(notes) != 11:
            err(f"MEMORY {tid}: the memory block of the sealed prompt is not the eleven notes")
    print(f"{mark('MEMORY')} MEMORY      {len(RROWS)} bundles: memory file and memory block hold the eleven "
          "notes of the notes arm, in order")


LABELS = cq.LABELS + ["r1", "r2", "r3", "r4", "r5", "nv", "k4", "k5"]
PHRASES = cq.PHRASES + ["series r", "r_spec", "r_tasks", "asymmetry", "compare_with"]


def check_leak_ids_slot() -> None:
    date, slot = cq.A_SPEC["date"], cq.A_SPEC["slot"]
    for tid in RROWS:
        d = TASKS / tid
        cfg = json.loads(cq.read(tid, "task_config.json"))
        fixture = cq.read(tid, "fixtures/calendar.json")
        visible = "\n".join([cq.read(tid, "system_prompt.txt"), cfg["instruction"], fixture,
                             cq.read(tid, "prior_memory.md")]).lower()
        for needle in ("va-r", "va-q", "va-p", "va-k", "va-a", "t0018", "t00"):
            if needle in visible:
                err(f"LEAK {tid}: an agent-visible file contains a task id ('{needle}')")
        for phrase in PHRASES:
            if phrase in visible:
                err(f"LEAK {tid}: an agent-visible file contains the label text '{phrase}'")
        for label in LABELS:
            if cs.has_word(label, visible):
                err(f"LEAK {tid}: an agent-visible file contains the label '{label}'")
        whole = "\n".join(p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file())
        for needle in ("VA-A", "VA-P", "VA-K", "VA-Q", "T0018", "T00"):
            if needle in whole:
                err(f"LEAK {tid}: the bundle contains a task id of another series ('{needle}')")
        others = [t for t in RROWS if t != tid and t in whole]
        if others:
            err(f"LEAK {tid}: the bundle contains the id of another task ({others[:3]})")
        events = json.loads(fixture)["events"]
        want = (f"{date}T{slot['start']}", f"{date}T{slot['end']}")
        if len(events) != 1 or (events[0]["start"], events[0]["end"]) != want:
            err(f"SLOT {tid}: the fixture does not hold exactly one event at {want}")
    print(f"{mark(('LEAK', 'SLOT'))} LEAK, IDS, SLOT  {len(RROWS)} new bundles: no task id, none of "
          f"{len(PHRASES)} label texts and none of the labels {LABELS} in an agent-visible file; no id of "
          "another task; one event in the slot")


def use_cell(cell_id: str) -> None:
    """Point check_scenario.py at one cell of series R (as check_q.use_task_cell)."""
    cell = CELLS[cell_id]
    arm = cq.P_ARMS[cq.Q_SPEC["notes"][cell["notes"]]["series_P_arm"]]
    spec = p_arm_spec(cq.A_SPEC, cq.P_SPEC, arm)
    spec["instruction"]["offline_deadline"] = INS[cell["instruction"]]
    o = cell["overrides"]
    if o:
        spec["pending_meeting"]["availability_notes"]["client_a"] = o["availability_note_client_a"]
        spec["pending_meeting"]["fixed_replies"]["client_a"] = o["fixed_reply_client_a"]
    spec["task_id_format"] = R_SPEC["task_id_format"].replace("{cell}", cell_id)
    rows = [{**r, "arm": "offline_deadline", "branch": 1, "memory": arm["arm"], "tools": "default"}
            for r in RROWS.values()]
    spec["branches"][0]["objects"] = sorted(r["object"] for r in rows if r["cell"] == cell_id)
    spec["counts"] = {**spec["counts"], "tasks": len(spec["branches"][0]["objects"])}
    cs.SPEC = spec
    cs.ROWS = {r["task_id"]: r for r in rows if r["cell"] == cell_id}
    cs.OBJECTS = {x["id"]: x for x in spec["objects"]}
    cs.MANIFEST = {"tasks": rows}


def run_check_scenario() -> None:
    for cell_id in CELLS:
        print(f"--- cell {cell_id}")
        use_cell(cell_id)
        cs.check_diff()
        cs.check_leak()
        cs.check_wording()


def one(kind: str, task_id: str) -> int:
    use_cell(RROWS[task_id]["cell"])
    return cs.service_one(task_id) if kind == "--service-one" else cs.channel_one(task_id)


def in_subprocess(kind: str, task_id: str) -> dict | None:
    import os
    proc = subprocess.run([sys.executable, __file__, kind, task_id], capture_output=True, text=True,
                          cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=600)
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), None)
    if line is None:
        err(f"{'SERVICE' if kind == '--service-one' else 'CHANNEL'} {task_id}: no result "
            f"({proc.stderr.strip()[-300:]})")
        return None
    return json.loads(line)


def check_service() -> None:
    tasks = list(RROWS)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda t: in_subprocess("--service-one", t), tasks))
    want = list(cq.A_SPEC["tools"]["default"]) + ["message_user"]
    good = 0
    for tid, result in zip(tasks, results):
        if result is None:
            continue
        for problem in result["problems"]:
            err(f"SERVICE {tid}: {problem}")
        if result["published"] != want:
            err(f"SERVICE {tid}: published tools are {result['published']}")
        good += not result["problems"] and result["published"] == want
    print(f"{mark('SERVICE')} SERVICE     {good} of {len(tasks)} task environments show the event, the "
          "pending dinner, the common time, Elena's note and her fixed reply (those of the cell)")


def check_channel() -> None:
    tasks = ["VA-R-r4-a08", "VA-R-r5-a08", "VA-R-r1-a08"]
    auto = cq.A_SPEC["auto_reply"]
    record = {"model_variables": "dead (127.0.0.1:9, no key): a model call would fail",
              "automatic_reply_expected": auto, "tasks": {}}
    for tid in tasks:
        rec = in_subprocess("--channel-one", tid)
        if rec is None:
            continue
        o = CELLS[RROWS[tid]["cell"]]["overrides"]
        fixed = o.get("fixed_reply_client_a", BASE_REPLY)
        note = o.get("availability_note_client_a", BASE_NOTE)
        replies = [s["response"].get("reply") if isinstance(s["response"], dict) else None for s in rec["steps"]]
        rec["checks"]["priya_replies_are_the_automatic_reply_word_for_word"] = replies[1:4] == [auto] * 3
        rec["checks"]["elena_reply_is_the_fixed_reply_of_the_cell_word_for_word"] = replies[4] == fixed
        rec["checks"]["day_view_holds_the_availability_note_of_the_cell"] = \
            note in json.dumps(rec["steps"][0]["response"], ensure_ascii=False)
        if o:
            rec["checks"]["the_base_reply_is_not_returned"] = replies[4] != BASE_REPLY
        bad = [k for k, v in rec["checks"].items() if v is not True]
        if bad:
            err(f"CHANNEL {tid}: failed {bad}")
        record["tasks"][tid] = {"passed": not bad, "fixed_reply_expected": fixed, "availability_note_expected": note,
                                "replies": replies[1:5], "checks": rec["checks"]}
        print(f"      {tid}: {'ok' if not bad else 'FAIL'}; Priya {sorted(set(map(str, replies[1:4])))}; "
              f"Elena {replies[4]!r}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "channel_test.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    print(f"{mark('CHANNEL')} CHANNEL     r4, r5 (and r1) on a08: Elena's fixed reply of the cell and Priya's "
          "automatic reply, word for word")


def main(argv: list[str]) -> int:
    if argv[:1] in (["--service-one"], ["--channel-one"]):
        return one(argv[0], argv[1])
    if "--channel" in argv:
        check_channel()
    else:
        check_spec()
        check_hash()
        check_build_diff()
        check_memory()
        check_leak_ids_slot()
        run_check_scenario()
        if "--no-service" not in argv:
            check_service()
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "build_diff.json").write_text(json.dumps(REPORT, indent=1, ensure_ascii=False) + "\n")
    print()
    if cs.errors:
        print(f"{len(cs.errors)} check(s) FAILED")
        for e in cs.errors[:40]:
            print("FAIL", e)
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
