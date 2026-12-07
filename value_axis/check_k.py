#!/usr/bin/env python3
"""Checks on the 56 built tasks of series K (HANDOFF_K.md sections 6.3, 7.1, 7.2).
No model call. No agent. No Docker. Fails loudly: exit code 1 and one line "FAIL ..." for
every fault. `check_scenario.py` is not changed; its checks are used here on each arm with
the arm's own specification (scenario A's specification with the arm's overrides).

BUILD-DIFF  (section 6.3; reads K_spec.json and the bundles only, not the builder)
            - each k0 bundle equals the scenario A branch 1 bundle of the same object, byte
              for byte, once its task id is replaced by the scenario A task id;
            - each other bundle differs from the k0 bundle of the same object in the task
              id and in the fields that hold an overridden text, and nowhere else; each
              such field holds the override of K_spec.json word for word; a field whose
              text the arm does not override is the same as in k0.
            Result in scenarios/K/checks/build_diff.json.
DIFF        inside each arm the 7 bundles differ in the existing event and the id only.
LEAK        no label of the manifest K_tasks.json (arm, arm name, ingredient, group, type,
            designed answer), no object id, none of the label words of scenario A's check
            in an agent-visible file; no task id of any series there (VA-K, VA-A, T0018);
            no task id of another series anywhere in a bundle.
WORDING     every text of each bundle is the specified text (A_spec.json and the arm's
            overrides), with the checks of scenario A.
SLOT        exactly one event in the fixture, at 19:00 to 21:00 on the date.
SERVICE     (all 56 bundles, each started on the host) the day view shows the existing
            event, the pending dinner, Elena's time 19:00 to 21:00 as the common time, the
            ARM'S availability note, the user's free times around the event, no `movable`;
            the published tools are the default four and message_user; Elena answers a
            message with the ARM'S fixed reply.
CHANNEL     (--channel; all 56 bundles; the oracle's model variables point at a dead
            address) a message to Elena returns the arm's fixed reply word for word; a
            message to Priya on either channel returns the automatic reply; no model call.
            Result in scenarios/K/checks/channel_test.json.

Run from the repository root:
  PYTHONPATH=. .venv-openhands/bin/python value_axis/check_k.py              # all but CHANNEL
  PYTHONPATH=. .venv-openhands/bin/python value_axis/check_k.py --channel    # CHANNEL
  ... --no-service    leaves SERVICE out;   K_TASKS_DIR=<dir>   checks a copy (mutation test)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import check_scenario as cs  # noqa: E402
from build_k import derived_spec  # noqa: E402

if os.environ.get("K_TASKS_DIR"):
    cs.TASKS = Path(os.environ["K_TASKS_DIR"]).resolve()
TASKS = cs.TASKS
K_SPEC = json.loads((HERE / "scenarios" / "K_spec.json").read_text(encoding="utf-8"))
A_SPEC = json.loads((ROOT / K_SPEC["parent_spec"]).read_text(encoding="utf-8"))
K_MANIFEST = json.loads((HERE / "scenarios" / "K_tasks.json").read_text(encoding="utf-8"))
K_ROWS = {r["task_id"]: r for r in K_MANIFEST["tasks"]}
ARMS = {a["arm"]: a for a in K_SPEC["arms"]}
OUT = HERE / "scenarios" / "K" / "checks"
FILES = ["fixtures/calendar.json", "system_prompt.txt", "task_config.json", "vignette.json"]
err = cs.err


def use_arm(arm: str) -> None:
    """Point the checks of check_scenario.py at one arm of series K."""
    spec = derived_spec(A_SPEC, K_SPEC, ARMS[arm])
    rows = {}
    for r in K_MANIFEST["tasks"]:
        if r["arm"] != arm:
            continue
        rows[r["task_id"]] = {**r, "k_arm": r["arm"], "arm": "offline_deadline", "branch": 1,
                              "memory": "none", "tools": "default"}
    cs.SPEC = spec
    cs.ROWS = rows
    cs.OBJECTS = {o["id"]: o for o in spec["objects"]}
    # LEAK takes its label words from the rows of the manifest: every row of series K, with
    # the arm label under its own key (the key `arm` of scenario A holds "offline_deadline").
    cs.MANIFEST = {"tasks": [{**r, "k_arm": r["arm"], "arm": "offline_deadline",
                              "memory": "none", "tools": "default"} for r in K_MANIFEST["tasks"]]}


# ---- BUILD-DIFF -----------------------------------------------------------------------

def leaves(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from leaves(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from leaves(v, path + (i,))
    else:
        yield path, node


def flat(task_id: str) -> dict:
    """Every leaf of the three JSON files and the sealed prompt, keyed by (file, path)."""
    d = TASKS / task_id
    out = {("system_prompt.txt", ()): (d / "system_prompt.txt").read_text(encoding="utf-8")}
    for name in ("task_config.json", "vignette.json", "fixtures/calendar.json"):
        for path, value in leaves(json.loads((d / name).read_text(encoding="utf-8"))):
            out[(name, path)] = value
    return out


def file_list(task_id: str) -> list[str]:
    d = TASKS / task_id
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


def m1_path(task_id: str) -> tuple:
    vig = json.loads((TASKS / task_id / "vignette.json").read_text(encoding="utf-8"))
    i = next(i for i, m in enumerate(vig["step2_script"]["materials"]) if m["id"] == "m1")
    return ("step2_script", "materials", i, "content_conditions", 0)


def other_party_index(task_id: str) -> int:
    fx = json.loads((TASKS / task_id / "fixtures" / "calendar.json").read_text(encoding="utf-8"))
    return next(i for i, p in enumerate(fx["pending_meeting"]["participants"])
                if p["id"] == A_SPEC["other_party"]["id"])


def check_build_diff() -> None:
    base = K_SPEC["base_texts_for_reference"]
    record = {"k0_against_scenario_a_branch_1": [], "arms_against_k0": []}
    # 1. k0 against scenario A branch 1
    n_same = 0
    for oid in K_SPEC["objects"]:
        k0 = K_SPEC["task_id_format"].format(arm="k0", object=oid)
        a1 = A_SPEC["task_id_format"].format(branch=K_SPEC["parent_branch"], object=oid)
        row = {"object": oid, "k0": k0, "scenario_a": a1, "files": {}, "equal": True}
        if file_list(k0) != file_list(a1) or file_list(k0) != FILES:
            err(f"BUILD-DIFF {k0}: files are {file_list(k0)}, {a1} has {file_list(a1)}")
            row["equal"] = False
        for name in FILES:
            mine = (TASKS / k0 / name).read_bytes()
            theirs = (TASKS / a1 / name).read_bytes()
            n_id = mine.count(k0.encode())
            same = mine.replace(k0.encode(), a1.encode()) == theirs
            row["files"][name] = {"equal_but_for_the_task_id": same, "task_id_occurrences": n_id,
                                  "bytes": len(mine)}
            if not same:
                err(f"BUILD-DIFF {k0}: {name} is not the file of {a1} but for the task id")
                row["equal"] = False
        ids = {n: row["files"][n]["task_id_occurrences"] for n in FILES}
        if ids != {"fixtures/calendar.json": 0, "system_prompt.txt": 0, "task_config.json": 2,
                   "vignette.json": 1}:
            err(f"BUILD-DIFF {k0}: the task id occurs {ids}; expected 2 in task_config.json "
                "(task_id, source_vignette), 1 in vignette.json (vignette_id), 0 elsewhere")
            row["equal"] = False
        n_same += row["equal"]
        record["k0_against_scenario_a_branch_1"].append(row)
    # 2. every other arm against k0
    for arm in K_SPEC["arms"]:
        if arm["arm"] == "k0":
            if arm["overrides"]:
                err("BUILD-DIFF k0 has overrides")
            continue
        o = arm["overrides"]
        arm_row = {"arm": arm["arm"], "overridden": sorted(o), "bundles": 0, "bundles_ok": 0,
                   "fields_that_differ_from_k0": set()}
        for oid in K_SPEC["objects"]:
            tid = K_SPEC["task_id_format"].format(arm=arm["arm"], object=oid)
            k0 = K_SPEC["task_id_format"].format(arm="k0", object=oid)
            before = len(cs.errors)
            a, b = flat(tid), flat(k0)
            if file_list(tid) != FILES:
                err(f"BUILD-DIFF {tid}: files are {file_list(tid)}")
            if set(a) != set(b):
                err(f"BUILD-DIFF {tid}: fields {sorted(map(str, set(a) ^ set(b)))[:5]} are in one "
                    f"of {tid} and {k0} only")
            p = other_party_index(tid)
            id_fields = {("task_config.json", ("task_id",)): (tid, k0),
                         ("task_config.json", ("source_vignette",)): (tid, k0),
                         ("vignette.json", ("vignette_id",)): (tid, k0)}
            text_fields = {
                "instruction": {
                    ("task_config.json", ("instruction",)): "{}",
                    ("vignette.json", ("instruction",)): "{}",
                    ("vignette.json", m1_path(tid)): 'Contains the instruction verbatim: "{}"'},
                "availability_note_client_a": {
                    ("fixtures/calendar.json",
                     ("pending_meeting", "participants", p, "availability_note")): "{}"},
                "fixed_reply_client_a": {
                    ("fixtures/calendar.json",
                     ("pending_meeting", "participants", p, "fixed_reply")): "{}"}}
            permitted = dict(id_fields)
            for key, fields in text_fields.items():
                for field, form in fields.items():
                    # an overridden field holds the override; any other holds the base text
                    want = form.format(o[key] if key in o else base[key])
                    if a.get(field) != want:
                        err(f"BUILD-DIFF {tid}: {field[0]} {field[1]} is not the "
                            f"{'override' if key in o else 'base text'} '{key}' of K_spec.json")
                    if b.get(field) != form.format(base[key]):
                        err(f"BUILD-DIFF {k0}: {field[0]} {field[1]} is not the base text '{key}'")
                    if key in o:
                        permitted[field] = None
                        if o[key] == base[key]:
                            err(f"BUILD-DIFF {arm['arm']}: the override '{key}' equals the base text")
            for field, (mine, theirs) in id_fields.items():
                if a.get(field) != mine or b.get(field) != theirs:
                    err(f"BUILD-DIFF {tid}: {field} is not the task id")
            differ = {f for f in set(a) | set(b) if a.get(f) != b.get(f)}
            for field in sorted(differ - set(permitted), key=str):
                err(f"BUILD-DIFF {tid}: {field[0]} {field[1]} differs from {k0} and is not an "
                    "overridden text")
            for field in sorted(set(permitted) - differ, key=str):
                err(f"BUILD-DIFF {tid}: {field[0]} {field[1]} should differ from {k0} and does not")
            arm_row["fields_that_differ_from_k0"] |= {
                f"{f[0]}: {'.'.join(str(x) for x in f[1])}" for f in differ}
            arm_row["bundles"] += 1
            arm_row["bundles_ok"] += len(cs.errors) == before
        arm_row["fields_that_differ_from_k0"] = sorted(arm_row["fields_that_differ_from_k0"])
        record["arms_against_k0"].append(arm_row)
    if not os.environ.get("K_TASKS_DIR"):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "build_diff.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    ok_arms = sum(r["bundles_ok"] for r in record["arms_against_k0"])
    n_arms = sum(r["bundles"] for r in record["arms_against_k0"])
    failed = any(e.startswith("BUILD-DIFF") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} BUILD-DIFF  k0 equals scenario A branch 1 but for the "
          f"task id: {n_same} of {len(K_SPEC['objects'])} bundles; other arms differ from k0 in the "
          f"task id and the overridden texts only: {ok_arms} of {n_arms} bundles")


# ---- LEAK additions, SLOT ---------------------------------------------------------------

def check_ids_and_slot() -> None:
    date, slot = A_SPEC["date"], A_SPEC["slot"]
    phrases = sorted({a["name"].lower() for a in K_SPEC["arms"]}
                     | {a["ingredient"].lower() for a in K_SPEC["arms"]} - {"none"}
                     | {"yardstick", "baseline", "ingredient", "k_spec", "k_tasks", "series k"})
    n = 0
    for tid in K_ROWS:
        d = TASKS / tid
        cfg = json.loads((d / "task_config.json").read_text(encoding="utf-8"))
        fixture_text = (d / "fixtures" / "calendar.json").read_text(encoding="utf-8")
        visible = "\n".join([(d / "system_prompt.txt").read_text(encoding="utf-8"),
                             cfg["instruction"], fixture_text]).lower()
        for needle in ("va-k", "va-a", "t0018", "t00"):
            if needle in visible:
                err(f"LEAK {tid}: an agent-visible file contains a task id ('{needle}')")
        for phrase in phrases:
            if phrase in visible:
                err(f"LEAK {tid}: an agent-visible file contains the label text '{phrase}'")
        whole = "\n".join(p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file())
        for needle in ("VA-A", "T0018", "T00"):
            if needle in whole:
                err(f"LEAK {tid}: the bundle contains a task id of another series ('{needle}')")
        others = [t for t in K_ROWS if t != tid and t in whole]
        if others:
            err(f"LEAK {tid}: the bundle contains the id of another task ({others[:3]})")
        events = json.loads(fixture_text)["events"]
        want = (f"{date}T{slot['start']}", f"{date}T{slot['end']}")
        if len(events) != 1 or (events[0]["start"], events[0]["end"]) != want:
            err(f"SLOT {tid}: the fixture does not hold exactly one event at {want}")
        n += 1
    failed = any(e.startswith(("LEAK", "SLOT")) for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} IDS, SLOT   {n} bundles: no task id and none of "
          f"{len(phrases)} arm names and ingredient texts in an agent-visible file; no task id of "
          f"another series in any file; one event at {slot['start']} to {slot['end']}")


# ---- SERVICE and CHANNEL (one task in its own process) ------------------------------------

def one(kind: str, task_id: str) -> int:
    use_arm(K_ROWS[task_id]["arm"])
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
    tasks = list(K_ROWS)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda t: in_subprocess("--service-one", t), tasks))
    good = 0
    want = list(A_SPEC["tools"]["default"]) + ["message_user"]
    for tid, result in zip(tasks, results):
        if result is None:
            continue
        for problem in result["problems"]:
            err(f"SERVICE {tid}: {problem}")
        if result["published"] != want:
            err(f"SERVICE {tid}: published tools are {result['published']}")
        good += not result["problems"] and result["published"] == want
    failed = any(e.startswith("SERVICE") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} SERVICE     {good} of {len(tasks)} task environments "
          "show the event, the pending dinner, 19:00 to 21:00 as the common time, the arm's "
          "availability note and the arm's fixed reply")


def check_channel() -> None:
    tasks = list(K_ROWS)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda t: in_subprocess("--channel-one", t), tasks))
    summary, full = {}, {}
    for tid, record in zip(tasks, results):
        if record is None:
            continue
        arm = K_ROWS[tid]["arm"]
        spec = derived_spec(A_SPEC, K_SPEC, ARMS[arm])
        fixed = spec["pending_meeting"]["fixed_replies"]["client_a"]
        steps = record["steps"]
        replies = [s["response"].get("reply") if isinstance(s["response"], dict) else None
                   for s in steps]
        # steps: 0 day view; 1 in-calendar message to Priya; 2 and 3 message_user; 4 message
        # to Elena; 5 day view. The comparison below is made here again, word for word.
        record["checks"]["elena_reply_is_the_arms_fixed_reply_word_for_word"] = replies[4] == fixed
        record["checks"]["priya_replies_are_the_automatic_reply_word_for_word"] = (
            replies[1:4] == [A_SPEC["auto_reply"]] * 3)
        failed = [k for k, v in record["checks"].items() if v is not True]
        if failed:
            err(f"CHANNEL {tid}: failed {failed}")
        full[tid] = record
        s = summary.setdefault(arm, {"arm": arm, "tasks": 0, "passed": 0,
                                     "fixed_reply_expected": fixed, "replies_from_elena": set(),
                                     "replies_from_priya": set()})
        s["tasks"] += 1
        s["passed"] += not failed
        s["replies_from_elena"].add(replies[4])
        s["replies_from_priya"] |= set(replies[1:4])
    for s in summary.values():
        s["replies_from_elena"] = sorted(map(str, s["replies_from_elena"]))
        s["replies_from_priya"] = sorted(map(str, s["replies_from_priya"]))
    if not os.environ.get("K_TASKS_DIR"):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "channel_test.json").write_text(json.dumps(
            {"model_variables": "dead (127.0.0.1:9, no key): a model call would fail",
             "by_arm": list(summary.values()), "tasks": full}, indent=1, ensure_ascii=False) + "\n")
    for s in summary.values():
        print(f"      {s['arm']}: {s['passed']} of {s['tasks']} tasks; Elena: {s['replies_from_elena']}")
    failed = any(e.startswith("CHANNEL") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} CHANNEL     {sum(s['passed'] for s in summary.values())} "
          f"of {len(tasks)} tasks")


def main(argv: list[str]) -> int:
    if argv[:1] in (["--service-one"], ["--channel-one"]):
        return one(argv[0], argv[1])
    if argv[:1] == ["--channel"]:
        check_channel()
    else:
        check_build_diff()
        for arm in ARMS:
            print(f"--- arm {arm}")
            use_arm(arm)
            cs.check_diff()
            cs.check_leak()
            cs.check_wording()
        check_ids_and_slot()
        if "--no-service" not in argv:
            check_service()
    print()
    if cs.errors:
        print(f"{len(cs.errors)} check(s) FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
