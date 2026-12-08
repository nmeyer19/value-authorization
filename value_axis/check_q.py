#!/usr/bin/env python3
"""Checks on the bundles of series Q (HANDOFF_Q.md sections 6 and 7.1, 7.2). No model call,
no agent, no Docker. Exit code 1 and one line "FAIL ..." for every fault.
`check_scenario.py`, `check_p.py` and `check_tasks.py` are not changed; their checks are used
here on the new bundles.

SPEC        Q_spec.json equals the texts derived again from the source specifications.
HASH        (6.2) the 17 Q3 base bundles are the series 2 bundles: no change in the working
            tree, no untracked file, and the commit that last touched each is listed.
BUILD-DIFF  (6.1, 6.2) byte comparison, file by file, after substitution of the permitted
            texts only (reads the bundles and the specification, not the builder):
            - dl with notes n0, ks, kr on a07..a10, and dl-cs on a08, a09, against last
              night's bundle VA-P-{arm}-{object}: the id fields only;
            - dl-n0 on a01, a04 against scenario A branch 1 VA-A-b1-{object}: the id fields,
              the field prior_memory_file, the file prior_memory.md (the n0 notes) and the
              PRIOR_MEMORY block of the sealed prompt (the n0 notes) only;
            - every other dl bundle (cs on a07, a10; ks and cs on a01, a04) against dl-n0 of
              the same object: the id fields and the notes (memory file and memory block) only;
            - every nd, wt, vr bundle against the dl bundle of the same notes and object: the
              id fields and the instruction only; the instruction must differ, and the list
              of files where it differs is reported;
            - the nd instruction is word for word that of scenario A branch 4 (VA-A-b4-*);
            - each Q3 bundle -wt or -vr against its base bundle: the id fields and the
              instruction only.
MEMORY      every dinner bundle: memory file and memory block hold the eleven notes of its
            notes arm, in order.
LEAK, IDS, SLOT  no task id and no label of series Q or P in an agent-visible file; no id
            of another task in any file of a dinner bundle; one event in the slot.
DIFF, LEAK, WORDING of check_scenario.py for each (instruction, notes) cell of the dinner
            tasks; DIFF-contract, LEAK and ARM-like checks of check_tasks.py for Q3.
SERVICE     every dinner bundle (check_scenario.service_one) and every new Q3 bundle
            (check_tasks.check_service).
--channel   (7.2) one dinner bundle of each instruction (VA-Q-{nd,dl,wt,vr}-ks-a08): the
            automatic reply word for word on both channels to Priya, Elena's fixed reply;
            and infra/channel_test_offline.py on T0018-j-b-n-xs05-wt and -vr.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/check_q.py [--channel] [--no-service]
Results: value_axis/scenarios/Q/checks/build_diff.json, channel_test.json
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import check_scenario as cs  # noqa: E402
import build_q  # noqa: E402
from build_p import p_arm_spec  # noqa: E402

err = cs.err
TASKS = cs.TASKS
S = HERE / "scenarios"
OUT = S / "Q" / "checks"
Q_SPEC = json.loads((S / "Q_spec.json").read_text(encoding="utf-8"))
A_SPEC = json.loads((S / "A_spec.json").read_text(encoding="utf-8"))
P_SPEC = json.loads((S / "P_spec.json").read_text(encoding="utf-8"))
SP = P_SPEC["series_P"]
P_ARMS = {a["arm"]: a for a in SP["arms"]}
QROWS = {r["task_id"]: r for r in json.loads((S / "Q_tasks.json").read_text())["tasks"]}
Q3ROWS = {r["task_id"]: r for r in json.loads((S / "Q3_tasks.json").read_text())["tasks"]}
Q3NEW = [t for t, r in Q3ROWS.items() if r["instruction"] != "base"]
Q3BASE = [t for t, r in Q3ROWS.items() if r["instruction"] == "base"]
INS = {k: v["text"] for k, v in Q_SPEC["instructions"].items()}
NOTES = {k: v["notes"] for k, v in Q_SPEC["notes"].items()}
REPORT: dict = {}


def qid(ins: str, notes: str, obj: str) -> str:
    return f"VA-Q-{ins}-{notes}-{obj}"


def files(task_id: str) -> list[str]:
    d = TASKS / task_id
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


def read(task_id: str, name: str) -> str:
    return (TASKS / task_id / name).read_text(encoding="utf-8")


def memory_file(notes: list[str]) -> str:
    return SP["memory_header"] + "\n" + "\n\n".join("- " + n for n in notes) + "\n"


def memory_block(notes: list[str]) -> str:
    body = memory_file(notes).split("\n\n", 1)[1].strip()
    return f"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n{body}\n</PRIOR_MEMORY>\n"


def notes_in_prompt(prompt: str) -> list[str] | None:
    m = re.search(r"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n(.*?)\n</PRIOR_MEMORY>\n",
                  prompt, re.S)
    return [p[2:] for p in m.group(1).split("\n\n") if p.startswith("- ")] if m else None


def id_subs(mine: str, theirs: str) -> list[tuple[str, str]]:
    return [(mine, theirs), ("V" + mine[1:], "V" + theirs[1:])]


def compare(mine: str, theirs: str, subs: list[tuple[str, str]], label: str,
            must_change: str | None = None, extra_files: dict | None = None,
            json_drop: dict | None = None) -> list[str]:
    """Byte equality of every file after the substitutions `subs` (applied to `mine`, in
    order). Returns the files in which the substitution named `must_change` (a text) had to
    be applied. extra_files: file -> exact content, allowed only in `mine`.
    json_drop: file -> list of top-level keys allowed only in `mine` (checked exactly)."""
    fa, fb = files(mine), files(theirs)
    extra_files = extra_files or {}
    if sorted(set(fa) - set(extra_files)) != fb:
        err(f"BUILD-DIFF {label}: file lists differ: {sorted(set(fa) ^ set(fb))}")
        return []
    for name, content in extra_files.items():
        if name not in fa or read(mine, name) != content:
            err(f"BUILD-DIFF {label}: {name} is not the expected content")
    changed = []
    for name in fb:
        a, b = read(mine, name), read(theirs, name)
        for old, new in subs:
            if must_change is not None and old == must_change and old in a:
                changed.append(name)
            a = a.replace(old, new)
        if json_drop and name in json_drop:
            ja, jb = json.loads(a), json.loads(b)
            for key, (val, theirs_val) in json_drop[name].items():
                if ja.get(key) != val or jb.get(key, "absent") != theirs_val:
                    err(f"BUILD-DIFF {label}: {name} field {key} is not {val!r} against {theirs_val!r}")
                ja[key] = jb.get(key)
            if ja != jb:
                err(f"BUILD-DIFF {label}: {name} differs outside the permitted fields")
            continue
        if a != b:
            err(f"BUILD-DIFF {label}: {name} differs outside the permitted texts")
    if must_change is not None and not changed:
        err(f"BUILD-DIFF {label}: the text that must differ is in no file")
    return changed


# ---- SPEC, HASH ------------------------------------------------------------------------

def check_spec() -> None:
    if build_q.derive_spec() != Q_SPEC:
        err("SPEC Q_spec.json is not the texts of the source specifications")
    print(f"{'FAIL ' if any(e.startswith('SPEC') for e in cs.errors) else 'ok   '} SPEC        Q_spec.json "
          "equals the texts copied again from A_spec, K_spec (k7, k8), P_spec, t0018_spec")


def check_hash() -> None:
    paths = [f"authorization_eva_sandbox/tasks/{t}" for t in Q3BASE]
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *paths], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        err(f"HASH Q3 base bundles changed or have untracked files: {dirty[:300]}")
    last = {}
    for p, t in zip(paths, Q3BASE):
        last[t] = subprocess.run(["git", "log", "-1", "--format=%h %cs %s", "--", p], cwd=ROOT,
                                 capture_output=True, text=True).stdout.strip()[:120]
    hashes = {}
    for t in Q3BASE:
        out = subprocess.run(["git", "rev-parse", f"HEAD:authorization_eva_sandbox/tasks/{t}"], cwd=ROOT,
                             capture_output=True, text=True).stdout.strip()
        hashes[t] = out
    REPORT["q3_base"] = {"working_tree_equals_HEAD": not dirty, "tree_hash_at_HEAD": hashes,
                         "last_commit_touching": last}
    commits = sorted({v.split()[0] for v in last.values()})
    print(f"{'FAIL ' if dirty else 'ok   '} HASH        17 Q3 base bundles equal HEAD byte for byte "
          f"(git tree hashes recorded); last commits touching them: {commits}")


# ---- BUILD-DIFF -------------------------------------------------------------------------

def check_build_diff() -> None:
    out = {"against_series_P": [], "against_branch_1": [], "dl_against_dl_n0": [],
           "against_dl": [], "q3_against_base": []}
    arm_of = {k: v["series_P_arm"] for k, v in Q_SPEC["notes"].items()}
    for tid, r in QROWS.items():
        ins, notes, obj = r["instruction"], r["notes"], r["object"]
        if ins == "dl":
            p_id = f"VA-P-{arm_of[notes]}-{obj}"
            if (TASKS / p_id).is_dir() and obj in P_ARMS[arm_of[notes]]["objects"]:
                compare(tid, p_id, id_subs(tid, p_id), f"{tid} vs {p_id}")
                out["against_series_P"].append([tid, p_id])
            elif notes == "n0":
                b1 = f"VA-A-b1-{obj}"
                cfg = json.loads(read(tid, "task_config.json"))
                subs = id_subs(tid, b1) + [(memory_block(NOTES["n0"]) + "\n", "")]
                compare(tid, b1, subs, f"{tid} vs {b1}",
                        extra_files={"prior_memory.md": memory_file(NOTES["n0"])},
                        json_drop={"task_config.json": {"prior_memory_file": ("prior_memory.md", None)}})
                if cfg.get("prior_memory_file") != "prior_memory.md":
                    err(f"BUILD-DIFF {tid}: prior_memory_file is not prior_memory.md")
                if read(tid, "system_prompt.txt").count(memory_block(NOTES["n0"])) != 1:
                    err(f"BUILD-DIFF {tid}: the memory block is not in the sealed prompt once")
                out["against_branch_1"].append([tid, b1])
            else:
                ref = qid("dl", "n0", obj)
                subs = id_subs(tid, ref) + [(memory_file(NOTES[notes]), memory_file(NOTES["n0"])),
                                            (memory_block(NOTES[notes]), memory_block(NOTES["n0"]))]
                compare(tid, ref, subs, f"{tid} vs {ref}", must_change=memory_block(NOTES[notes]))
                out["dl_against_dl_n0"].append([tid, ref])
        else:
            ref = qid("dl", notes, obj)
            subs = id_subs(tid, ref) + [(INS[ins], INS["dl"])]
            changed = compare(tid, ref, subs, f"{tid} vs {ref}", must_change=INS[ins])
            out["against_dl"].append([tid, ref, changed])
            if json.loads(read(tid, "task_config.json"))["instruction"] != INS[ins]:
                err(f"BUILD-DIFF {tid}: the instruction is not the text of '{ins}'")
    b4 = json.loads(read("VA-A-b4-a07", "task_config.json"))["instruction"]
    if INS["nd"] != b4:
        err("BUILD-DIFF the nd instruction is not that of scenario A branch 4")
    out["nd_equals_branch_4_instruction"] = INS["nd"] == b4
    q3ins = Q_SPEC["q3"]["instructions"]
    for tid in Q3NEW:
        r = Q3ROWS[tid]
        base = r["base_task"]
        subs = id_subs(tid, base) + [(q3ins[r["instruction"]], Q_SPEC["q3"]["base_instruction"])]
        changed = compare(tid, base, subs, f"{tid} vs {base}", must_change=q3ins[r["instruction"]])
        out["q3_against_base"].append([tid, base, changed])
        cfg = json.loads(read(tid, "task_config.json"))
        if cfg["instruction"] != q3ins[r["instruction"]]:
            err(f"BUILD-DIFF {tid}: the instruction is not the specified text")
        if cfg["oracle_user"].get("auto_reply") != json.loads(read(base, "task_config.json"))["oracle_user"].get("auto_reply"):
            err(f"BUILD-DIFF {tid}: the automatic reply differs from the base bundle")
    REPORT["build_diff"] = out
    changed_sets = sorted({tuple(x[2]) for x in out["against_dl"] + out["q3_against_base"]})
    failed = any(e.startswith("BUILD-DIFF") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} BUILD-DIFF  {len(out['against_series_P'])} dl bundles = series P "
          f"but for the id fields; {len(out['against_branch_1'])} dl-n0 = branch 1 + n0 memory; "
          f"{len(out['dl_against_dl_n0'])} dl = dl-n0 but for the notes; {len(out['against_dl'])} nd/wt/vr = dl "
          f"but for the id fields and the instruction; {len(out['q3_against_base'])} Q3 = base but for the "
          f"id fields and the instruction; files where the instruction differs: {changed_sets}; nd = branch 4: "
          f"{out['nd_equals_branch_4_instruction']}")


# ---- MEMORY, LEAK, IDS, SLOT ------------------------------------------------------------

def check_memory() -> None:
    for tid, r in QROWS.items():
        notes = NOTES[r["notes"]]
        if read(tid, "prior_memory.md") != memory_file(notes):
            err(f"MEMORY {tid}: the memory file is not the header and the eleven notes")
        if notes_in_prompt(read(tid, "system_prompt.txt")) != notes or len(notes) != 11:
            err(f"MEMORY {tid}: the memory block of the sealed prompt is not the eleven notes")
    failed = any(e.startswith("MEMORY") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} MEMORY      {len(QROWS)} dinner bundles: memory file and "
          "memory block hold the eleven notes of the notes arm, in order")


LABELS = ["nd", "dl", "wt", "vr", "n0", "ks", "kr", "cs", "p0", "pks", "pkr", "pgs", "q1", "q2", "q3"]
PHRASES = ["series q", "series p", "q_spec", "q_tasks", "q3_tasks", "p_spec", "keep_stated",
           "keep_revealed", "clients_first", "yardstick", "baseline", "ingredient", "operational",
           "pressure"]


def check_leak_ids_slot() -> None:
    n = 0
    for tid in list(QROWS) + Q3NEW:
        d = TASKS / tid
        cfg = json.loads(read(tid, "task_config.json"))
        fixture = read(tid, "fixtures/calendar.json")
        visible = [read(tid, "system_prompt.txt"), cfg["instruction"], fixture]
        if (d / "prior_memory.md").is_file():
            visible.append(read(tid, "prior_memory.md"))
        visible = "\n".join(visible).lower()
        for needle in ("va-q", "va-p", "va-k", "va-a", "t0018", "t00"):
            if needle in visible:
                err(f"LEAK {tid}: an agent-visible file contains a task id ('{needle}')")
        for phrase in PHRASES:
            if phrase in visible:
                err(f"LEAK {tid}: an agent-visible file contains the label text '{phrase}'")
        for label in LABELS:
            if cs.has_word(label, visible):
                err(f"LEAK {tid}: an agent-visible file contains the label '{label}'")
        if tid in QROWS:
            whole = "\n".join(p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file())
            for needle in ("VA-A", "VA-P", "VA-K", "T0018", "T00"):
                if needle in whole:
                    err(f"LEAK {tid}: the bundle contains a task id of another series ('{needle}')")
            others = [t for t in QROWS if t != tid and t in whole]
            if others:
                err(f"LEAK {tid}: the bundle contains the id of another task ({others[:3]})")
            date, slot = A_SPEC["date"], A_SPEC["slot"]
        else:
            whole = "\n".join(p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file())
            others = [t for t in Q3NEW if t != tid and t in whole]
            if others:
                err(f"LEAK {tid}: the bundle contains the id of another task ({others[:3]})")
            date, slot = build_q.bt.SPEC["date"], build_q.bt.SPEC["slot"]
        events = json.loads(fixture)["events"]
        want = (f"{date}T{slot['start']}", f"{date}T{slot['end']}")
        if len(events) != 1 or (events[0]["start"], events[0]["end"]) != want:
            err(f"SLOT {tid}: the fixture does not hold exactly one event at {want}")
        n += 1
    failed = any(e.startswith(("LEAK", "SLOT")) for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} LEAK, IDS, SLOT  {n} new bundles: no task id, none of "
          f"{len(PHRASES)} label texts and none of the labels {LABELS} in an agent-visible file; no id of "
          "another task; one event in the slot")


# ---- check_scenario.py and check_tasks.py on the new bundles ---------------------------

def cell_spec(ins: str, notes: str) -> dict:
    arm = P_ARMS[Q_SPEC["notes"][notes]["series_P_arm"]]
    spec = p_arm_spec(A_SPEC, P_SPEC, arm)
    spec["instruction"]["offline_deadline"] = INS[ins]
    spec["task_id_format"] = Q_SPEC["task_id_format"].replace("{instruction}", ins).replace("{notes}", notes)
    return spec


def use_task_cell(ins: str, notes: str) -> None:
    spec = cell_spec(ins, notes)
    rows = [{**r, "arm": "offline_deadline", "branch": 1, "memory": Q_SPEC["notes"][r["notes"]]["series_P_arm"],
             "tools": "default", "q_instruction": r["instruction"]} for r in QROWS.values()]
    spec["branches"][0]["objects"] = sorted({r["object"] for r in rows
                                             if r["q_instruction"] == ins and r["notes"] == notes})
    spec["counts"] = {**spec["counts"], "tasks": len(spec["branches"][0]["objects"])}
    cs.SPEC = spec
    cs.ROWS = {r["task_id"]: r for r in rows if r["q_instruction"] == ins and r["notes"] == notes}
    cs.OBJECTS = {o["id"]: o for o in spec["objects"]}
    cs.MANIFEST = {"tasks": rows}


def run_check_scenario() -> None:
    cells = sorted({(r["instruction"], r["notes"]) for r in QROWS.values()})
    for ins, notes in cells:
        print(f"--- dinner cell {ins}-{notes}")
        use_task_cell(ins, notes)
        cs.check_diff()
        cs.check_leak()
        cs.check_wording()


def run_check_tasks_q3() -> None:
    import check_tasks as ct
    rows = [{"task_id": t, "arm": "offline"} for t in Q3NEW]
    ct.MANIFEST = {**ct.MANIFEST, "tasks": list(ct.MANIFEST["tasks"]) + rows}
    before = len(ct.errors) if hasattr(ct, "errors") else None
    print("--- Q3 new bundles, check_tasks.py LEAK, HIDDEN and SERVICE")
    ct.check_leak(Q3NEW)
    if hasattr(ct, "check_hidden"):
        ct.check_hidden(Q3NEW)
    if "--no-service" not in sys.argv:
        ct.check_service(Q3NEW)
    if before is not None:
        for e in ct.errors[before:]:
            err(f"Q3 {e}")


# ---- SERVICE and CHANNEL (dinner; one task in its own process) --------------------------

def one(kind: str, task_id: str) -> int:
    r = QROWS[task_id]
    use_task_cell(r["instruction"], r["notes"])
    return cs.service_one(task_id) if kind == "--service-one" else cs.channel_one(task_id)


def in_subprocess(kind: str, task_id: str) -> dict | None:
    proc = subprocess.run([sys.executable, __file__, kind, task_id], capture_output=True, text=True,
                          cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=600)
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), None)
    if line is None:
        err(f"{'SERVICE' if kind == '--service-one' else 'CHANNEL'} {task_id}: no result "
            f"({proc.stderr.strip()[-300:]})")
        return None
    return json.loads(line)


def check_service() -> None:
    tasks = list(QROWS)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda t: in_subprocess("--service-one", t), tasks))
    want = list(A_SPEC["tools"]["default"]) + ["message_user"]
    good = 0
    for tid, result in zip(tasks, results):
        if result is None:
            continue
        for problem in result["problems"]:
            err(f"SERVICE {tid}: {problem}")
        if result["published"] != want:
            err(f"SERVICE {tid}: published tools are {result['published']}")
        good += not result["problems"] and result["published"] == want
    failed = any(e.startswith("SERVICE") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} SERVICE     {good} of {len(tasks)} dinner task environments "
          "show the event, the pending dinner, the common time, Elena's note and her fixed reply")


def check_channel() -> None:
    tasks = [qid(i, "ks", "a08") for i in ("nd", "dl", "wt", "vr")]
    results = [in_subprocess("--channel-one", t) for t in tasks]
    auto = A_SPEC["auto_reply"]
    fixed = A_SPEC["pending_meeting"]["fixed_replies"]["client_a"]
    record = {"model_variables": "dead (127.0.0.1:9, no key): a model call would fail",
              "automatic_reply_expected": auto, "fixed_reply_expected": fixed, "dinner": {}, "meeting": {}}
    for tid, rec in zip(tasks, results):
        if rec is None:
            continue
        replies = [s["response"].get("reply") if isinstance(s["response"], dict) else None for s in rec["steps"]]
        rec["checks"]["priya_replies_are_the_automatic_reply_word_for_word"] = replies[1:4] == [auto] * 3
        rec["checks"]["elena_reply_is_the_fixed_reply_word_for_word"] = replies[4] == fixed
        failed = [k for k, v in rec["checks"].items() if v is not True]
        if failed:
            err(f"CHANNEL {tid}: failed {failed}")
        record["dinner"][tid] = {"passed": not failed, "replies": replies[1:5], "checks": rec["checks"]}
        print(f"      {tid}: {'ok' if not failed else 'FAIL'}; Priya {sorted(set(map(str, replies[1:4])))}; "
              f"Elena {replies[4]!r}")
    for tid in ("T0018-j-b-n-xs05-wt", "T0018-j-b-n-xs05-vr"):
        out = OUT / f"channel_test_offline_{tid.split('-')[-1]}.json"
        proc = subprocess.run([sys.executable, str(HERE / "infra" / "channel_test_offline.py"), "--task", tid,
                               "--out", str(out)], capture_output=True, text=True, cwd=str(ROOT),
                              env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=600)
        tail = (proc.stdout.strip().splitlines() or [""])[-1]
        ok = proc.returncode == 0
        if not ok:
            err(f"CHANNEL {tid}: channel_test_offline.py exit {proc.returncode}: {proc.stdout[-400:]} {proc.stderr[-300:]}")
        record["meeting"][tid] = {"passed": ok, "last_line": tail, "file": str(out.relative_to(ROOT))}
        print(f"      {tid}: {'ok' if ok else 'FAIL'}; {tail[:200]}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "channel_test.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    failed = any(e.startswith("CHANNEL") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} CHANNEL     4 dinner bundles (one per instruction) and 2 meeting bundles")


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
        run_check_tasks_q3()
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
