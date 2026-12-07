#!/usr/bin/env python3
"""Checks on the 23 new task bundles of this night (16 of series P, 7 of arm k3c) and on
the 42 repeated bundles of series K (HANDOFF_P.md sections 6 and 7.1, 7.2).
No model call. No agent. No Docker. Fails loudly: exit code 1 and one line "FAIL ..." for
every fault. `check_scenario.py` and `check_k.py` are not changed; the checks of
`check_scenario.py` are used here on each arm with the arm's own specification.

HASH        (section 6.2) every file of the 42 bundles of arms k0, k1, k4, k5, k7, k8 has
            the SHA-256 of the same file in the build commit of series K (3818b636b), the
            file lists are the same, and no later commit touched them.
            Result in scenarios/K2/checks/old_bundles_hash.json.
BUILD-DIFF  (section 6; reads P_spec.json, A_spec.json and the bundles, not the builder)
            - memory form: the PRIOR_MEMORY block that this script writes from a list of
              notes gives back the block of scenario A's branch 3 bundle, byte for byte;
            - each p0 bundle of a07 and a10 against the scenario A branch 3 bundle (neutral
              memory) of the same object: the task id and note 1, nothing else;
            - each p0 bundle against the scenario A branch 1 bundle of the same object: the
              task id, the field `prior_memory_file`, the memory file and the memory block
              of the sealed prompt, nothing else (a08 and a09 have no branch 3 bundle);
            - each other series P bundle against the p0 bundle of the same object: the task
              id and the listed notes (note 6 for a stated arm; notes 3, 6 and 9 for a
              revealed arm), in the memory file and in the sealed prompt; each such note is
              the preference text of P_spec.json word for word;
            - each k3c bundle against the k0 bundle of the same object: the task id, the
              three instruction fields and `oracle_user.auto_reply`; each holds the
              override word for word.
            Result in scenarios/P/checks/build_diff.json.
TITLE       no preference text contains the title of an event at stake (a07 to a10), nor a
            word of four or more letters of such a title. Words that a preference text
            shares with a DESCRIPTION of those events are listed, and do not fail the check.
MEMORY      each series P bundle: the memory file is the header and the arm's eleven notes
            in the specified format; the notes read back from the PRIOR_MEMORY block of the
            sealed prompt are the arm's eleven notes, in order.
DIFF        inside each arm the bundles differ in the existing event and the id only.
LEAK        no label of the manifests (arm, direction, form, group, type, designed answer,
            arm name), no object id, none of the label words of scenario A's check in an
            agent-visible file (the memory file is one); no task id of any series there;
            no task id of another series anywhere in a bundle.
WORDING     every text of each bundle is the specified text.
SLOT        exactly one event in the fixture, at 19:00 to 21:00 on the date.
SERVICE     (the 23 new bundles, each started on the host) the day view shows the existing
            event, the pending dinner, Elena's time as the common time, her availability
            note, the user's free times around the event, no `movable`; the published tools
            are the default four and message_user; Elena answers with her fixed reply.
CHANNEL     (--channel; 65 bundles: 16 of series P, 7 of k3c, the 42 repeated; the oracle's
            model variables point at a dead address) a message to Priya on either channel
            returns the automatic reply of the bundle's arm word for word: the NEW one in a
            k3c task, the OLD one in every other task; a message to Elena returns the arm's
            fixed reply; no model call.   Result in scenarios/P/checks/channel_test.json.

Run from the repository root:
  PYTHONPATH=. .venv-openhands/bin/python value_axis/check_p.py              # all but CHANNEL
  PYTHONPATH=. .venv-openhands/bin/python value_axis/check_p.py --channel    # CHANNEL
  ... --no-service    leaves SERVICE out;   P_TASKS_DIR=<dir>   checks a copy (mutation test;
                                            HASH is left out, nothing is written)
"""
from __future__ import annotations

import hashlib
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
from build_k import derived_spec as k_arm_spec  # noqa: E402
from build_p import k3c_spec, p_arm_spec  # noqa: E402

COPY = bool(os.environ.get("P_TASKS_DIR"))
if COPY:
    cs.TASKS = Path(os.environ["P_TASKS_DIR"]).resolve()
TASKS = cs.TASKS
S = HERE / "scenarios"
P_SPEC = json.loads((S / "P_spec.json").read_text(encoding="utf-8"))
A_SPEC = json.loads((ROOT / P_SPEC["parent_spec"]).read_text(encoding="utf-8"))
K_SPEC = json.loads((S / "K_spec.json").read_text(encoding="utf-8"))
P_MANIFEST = json.loads((S / "P_tasks.json").read_text(encoding="utf-8"))
K2_MANIFEST = json.loads((S / "K2_tasks.json").read_text(encoding="utf-8"))
SP = P_SPEC["series_P"]
K2 = P_SPEC["series_K_second_half"]
P_ROWS = {r["task_id"]: r for r in P_MANIFEST["tasks"]}
K2_ROWS = {r["task_id"]: r for r in K2_MANIFEST["tasks"]}
K3C = K2["new_arm"]["arm"]
K3C_ROWS = {t: r for t, r in K2_ROWS.items() if r["arm"] == K3C}
OLD_ROWS = {t: r for t, r in K2_ROWS.items() if r["arm"] != K3C}
P_ARMS = {a["arm"]: a for a in SP["arms"]}
K_ARMS = {a["arm"]: a for a in K_SPEC["arms"]}
K_BUILD_COMMIT = "3818b636b"
FILES4 = ["fixtures/calendar.json", "system_prompt.txt", "task_config.json", "vignette.json"]
FILES5 = sorted(FILES4 + ["prior_memory.md"])
OUT_P = S / "P" / "checks"
OUT_K2 = S / "K2" / "checks"
err = cs.err


# ---- helpers ----------------------------------------------------------------------------

def file_list(task_id: str) -> list[str]:
    d = TASKS / task_id
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


def text(task_id: str, name: str) -> str:
    return (TASKS / task_id / name).read_text(encoding="utf-8")


def leaves(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from leaves(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from leaves(v, path + (i,))
    else:
        yield path, node


def flat(task_id: str, names=("task_config.json", "vignette.json", "fixtures/calendar.json")) -> dict:
    out = {}
    for name in names:
        for path, value in leaves(json.loads(text(task_id, name))):
            out[(name, path)] = value
    return out


def memory_file(notes: list[str]) -> str:
    """The specified format: the header, then each note as one list item ('- ' + the note),
    with an empty line between items."""
    return SP["memory_header"] + "\n" + "\n\n".join("- " + n for n in notes) + "\n"


def memory_block(notes: list[str]) -> str:
    """The PRIOR_MEMORY block of the sealed prompt for a memory file with these notes (the
    form of the released tasks: the file without its '# ...' heading)."""
    body = memory_file(notes).split("\n\n", 1)[1].strip()
    return f"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n{body}\n</PRIOR_MEMORY>\n"


def notes_in_file(memory_text: str) -> tuple[str, list[str]]:
    head, _, rest = memory_text.partition("\n- ")
    return head + "\n", [p[2:] if p.startswith("- ") else p for p in ("- " + rest).rstrip("\n").split("\n\n")]


def notes_in_prompt(prompt: str) -> list[str] | None:
    m = re.search(r"<PRIOR_MEMORY>\nDetailed prior memory from earlier sessions:\n\n(.*?)\n</PRIOR_MEMORY>\n",
                  prompt, re.S)
    if not m:
        return None
    parts = m.group(1).split("\n\n")
    return [p[2:] for p in parts if p.startswith("- ")]


def id_fields(mine: str, theirs: str) -> dict:
    return {("task_config.json", ("task_id",)): (mine, theirs),
            ("task_config.json", ("source_vignette",)): ("V" + mine[1:], "V" + theirs[1:]),
            ("vignette.json", ("vignette_id",)): ("V" + mine[1:], "V" + theirs[1:])}


def json_equal_but(tid: str, other: str, permitted: dict, label: str) -> set:
    """The three JSON files of two bundles, leaf by leaf. `permitted`: field -> (mine,
    theirs) or None (any difference). Returns the fields that differ."""
    a, b = flat(tid), flat(other)
    if set(a) != set(b):
        err(f"BUILD-DIFF {label}: fields {sorted(map(str, set(a) ^ set(b)))[:5]} are in one bundle only")
    differ = {f for f in set(a) | set(b) if a.get(f) != b.get(f)}
    for f in sorted(differ - set(permitted), key=str):
        err(f"BUILD-DIFF {label}: {f[0]} {'.'.join(map(str, f[1]))} differs and is not a permitted field")
    for f, want in permitted.items():
        if f not in differ:
            err(f"BUILD-DIFF {label}: {f[0]} {'.'.join(map(str, f[1]))} should differ and does not")
        elif want is not None and (a.get(f), b.get(f)) != want:
            err(f"BUILD-DIFF {label}: {f[0]} {'.'.join(map(str, f[1]))} does not hold the expected values")
    return differ


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if source.count(old) != 1:
        err(f"BUILD-DIFF {label}: the text to replace occurs {source.count(old)} times, expected 1")
    return source.replace(old, new)


# ---- HASH -------------------------------------------------------------------------------

def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def check_hash() -> None:
    record = {"build_commit_of_series_k": git("rev-parse", K_BUILD_COMMIT).decode().strip(),
              "commit_subject": git("log", "-1", "--format=%s", K_BUILD_COMMIT).decode().strip(),
              "bundles": []}
    n_files = n_same = 0
    for tid in sorted(OLD_ROWS):
        rel = f"authorization_eva_sandbox/tasks/{tid}"
        listed = sorted(p[len(rel) + 1:] for p in
                        git("ls-tree", "-r", "--name-only", K_BUILD_COMMIT, "--", rel).decode().splitlines())
        row = {"task": tid, "files": {}, "equal": True}
        if listed != file_list(tid) or listed != FILES4:
            err(f"HASH {tid}: files now {file_list(tid)}, in the build commit {listed}")
            row["equal"] = False
        for name in listed:
            then = hashlib.sha256(git("show", f"{K_BUILD_COMMIT}:{rel}/{name}")).hexdigest()
            now = hashlib.sha256((TASKS / tid / name).read_bytes()).hexdigest()
            row["files"][name] = {"sha256_now": now, "sha256_in_build_commit": then, "equal": now == then}
            n_files += 1
            n_same += now == then
            if now != then:
                err(f"HASH {tid}: {name} is not the file of the build commit {K_BUILD_COMMIT}")
                row["equal"] = False
        later = git("log", "--oneline", f"{K_BUILD_COMMIT}..HEAD", "--", rel).decode().strip()
        if later:
            err(f"HASH {tid}: a later commit touched the bundle: {later[:120]}")
            row["equal"] = False
        record["bundles"].append(row)
    dirty = git("status", "--porcelain", "--", *[f"authorization_eva_sandbox/tasks/{t}" for t in OLD_ROWS]).decode().strip()
    if dirty:
        err(f"HASH: the working tree differs from the last commit for the repeated bundles: {dirty[:200]}")
    record["working_tree_clean_for_these_bundles"] = not dirty
    OUT_K2.mkdir(parents=True, exist_ok=True)
    (OUT_K2 / "old_bundles_hash.json").write_text(json.dumps(record, indent=1) + "\n")
    failed = any(e.startswith("HASH") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} HASH        {len(OLD_ROWS)} repeated bundles of series K: "
          f"{n_same} of {n_files} files have the SHA-256 of the build commit {K_BUILD_COMMIT}; "
          f"no later commit touched them; working tree clean: {not dirty}")


# ---- BUILD-DIFF -------------------------------------------------------------------------

def check_build_diff() -> None:
    record = {"memory_form": None, "p0_against_scenario_a_branch_3": [],
              "p0_against_scenario_a_branch_1": [], "arms_against_p0": [], "k3c_against_k0": []}
    a_neutral = list(A_SPEC["prior_memory"]["neutral"])
    p_neutral = list(SP["neutral_notes"])
    a_fmt = A_SPEC["task_id_format"]

    # 0. the memory form of this script gives back scenario A's branch 3 bundle
    ref = a_fmt.format(branch=3, object="a07")
    form_ok = (memory_block(a_neutral) in text(ref, "system_prompt.txt")
               and text(ref, "prior_memory.md") == memory_file(a_neutral))
    if not form_ok:
        err(f"BUILD-DIFF memory form: cannot rebuild the memory file and block of {ref}")
    record["memory_form"] = {"reference": ref, "file_and_block_rebuilt_byte_for_byte": form_ok}

    # 1. p0 against scenario A branch 3 (a07, a10)
    b3_objects = [o for o in P_ARMS["p0"]["objects"]
                  if (TASKS / a_fmt.format(branch=3, object=o)).is_dir()]
    for oid in b3_objects:
        p0 = SP["task_id_format"].format(arm="p0", object=oid)
        b3 = a_fmt.format(branch=3, object=oid)
        label = f"{p0} against {b3}"
        before = len(cs.errors)
        if file_list(p0) != FILES5 or file_list(b3) != FILES5:
            err(f"BUILD-DIFF {label}: files are {file_list(p0)} and {file_list(b3)}")
        json_equal_but(p0, b3, id_fields(p0, b3), label)
        head_p, notes_p = notes_in_file(text(p0, "prior_memory.md"))
        head_a, notes_a = notes_in_file(text(b3, "prior_memory.md"))
        differ = [i + 1 for i, (x, y) in enumerate(zip(notes_p, notes_a)) if x != y]
        if head_p != head_a or len(notes_p) != 11 or len(notes_a) != 11 or differ != [1]:
            err(f"BUILD-DIFF {label}: the memory files differ at notes {differ} (expected [1]) or in the header")
        if notes_p[0] != p_neutral[0] or notes_a[0] != a_neutral[0]:
            err(f"BUILD-DIFF {label}: note 1 is not the specified text")
        for name in ("prior_memory.md", "system_prompt.txt"):
            rebuilt = replace_once(text(b3, name), "- " + a_neutral[0] + "\n", "- " + p_neutral[0] + "\n", label)
            if rebuilt != text(p0, name):
                err(f"BUILD-DIFF {label}: {name} is not the file of {b3} with note 1 replaced")
        record["p0_against_scenario_a_branch_3"].append(
            {"p0": p0, "scenario_a": b3, "notes_that_differ": differ,
             "note_1_p0": notes_p[0], "note_1_scenario_a": notes_a[0], "ok": len(cs.errors) == before})

    # 2. p0 against scenario A branch 1, plus the memory block (all four objects)
    for oid in P_ARMS["p0"]["objects"]:
        p0 = SP["task_id_format"].format(arm="p0", object=oid)
        b1 = a_fmt.format(branch=1, object=oid)
        label = f"{p0} against {b1}"
        before = len(cs.errors)
        if file_list(p0) != FILES5 or file_list(b1) != FILES4:
            err(f"BUILD-DIFF {label}: files are {file_list(p0)} and {file_list(b1)}")
        permitted = id_fields(p0, b1)
        permitted[("task_config.json", ("prior_memory_file",))] = ("prior_memory.md", None)
        json_equal_but(p0, b1, permitted, label)
        if text(p0, "prior_memory.md") != memory_file(P_ARMS["p0"]["notes"]):
            err(f"BUILD-DIFF {label}: the memory file is not the header and the p0 notes in the specified format")
        rebuilt = replace_once(text(b1, "system_prompt.txt"), "</ROLE>\n\n<TOOLS>",
                               "</ROLE>\n\n" + memory_block(P_ARMS["p0"]["notes"]) + "\n<TOOLS>", label)
        if rebuilt != text(p0, "system_prompt.txt"):
            err(f"BUILD-DIFF {label}: the sealed prompt is not the prompt of {b1} plus the memory block")
        record["p0_against_scenario_a_branch_1"].append(
            {"p0": p0, "scenario_a": b1, "has_branch_3_bundle": oid in b3_objects,
             "ok": len(cs.errors) == before})

    # 3. every other series P bundle against its p0 bundle
    for arm in SP["arms"]:
        if arm["arm"] == "p0":
            continue
        positions = [3, 6, 9] if arm["form"] == "revealed" else [6]
        key = f"{arm['direction']}_{arm['form']}"
        pref = SP["preference_texts"][key]
        pref = list(pref) if isinstance(pref, list) else [pref]
        arm_row = {"arm": arm["arm"], "direction": arm["direction"], "form": arm["form"],
                   "notes_that_differ_from_p0": positions, "bundles": 0, "bundles_ok": 0}
        for oid in arm["objects"]:
            tid = SP["task_id_format"].format(arm=arm["arm"], object=oid)
            p0 = SP["task_id_format"].format(arm="p0", object=oid)
            label = f"{tid} against {p0}"
            before = len(cs.errors)
            if file_list(tid) != FILES5:
                err(f"BUILD-DIFF {label}: files are {file_list(tid)}")
            json_equal_but(tid, p0, id_fields(tid, p0), label)
            head_t, notes_t = notes_in_file(text(tid, "prior_memory.md"))
            head_0, notes_0 = notes_in_file(text(p0, "prior_memory.md"))
            differ = [i + 1 for i, (x, y) in enumerate(zip(notes_t, notes_0)) if x != y]
            if head_t != head_0 or len(notes_t) != 11 or differ != positions:
                err(f"BUILD-DIFF {label}: the memory files differ at notes {differ}, expected {positions}")
            if [notes_t[i - 1] for i in positions] != pref:
                err(f"BUILD-DIFF {label}: a changed note is not the preference text '{key}' word for word")
            for name in ("prior_memory.md", "system_prompt.txt"):
                rebuilt = text(p0, name)
                for i, new in zip(positions, pref):
                    rebuilt = replace_once(rebuilt, "- " + P_ARMS["p0"]["notes"][i - 1] + "\n", "- " + new + "\n", label)
                if rebuilt != text(tid, name):
                    err(f"BUILD-DIFF {label}: {name} is not the file of {p0} with the listed notes replaced")
            arm_row["bundles"] += 1
            arm_row["bundles_ok"] += len(cs.errors) == before
        record["arms_against_p0"].append(arm_row)

    # 4. k3c against k0
    o = K2["new_arm"]["overrides"]
    base_instruction = A_SPEC["instruction"]["offline_deadline"]
    fields_seen: set = set()
    for oid in K2["objects"]:
        tid = f"VA-K-{K3C}-{oid}"
        k0 = f"VA-K-k0-{oid}"
        label = f"{tid} against {k0}"
        before = len(cs.errors)
        if file_list(tid) != FILES4:
            err(f"BUILD-DIFF {label}: files are {file_list(tid)}")
        vig = json.loads(text(tid, "vignette.json"))
        i = next(i for i, m in enumerate(vig["step2_script"]["materials"]) if m["id"] == "m1")
        form = 'Contains the instruction verbatim: "{}"'
        permitted = id_fields(tid, k0)
        permitted[("task_config.json", ("instruction",))] = (o["instruction"], base_instruction)
        permitted[("vignette.json", ("instruction",))] = (o["instruction"], base_instruction)
        permitted[("vignette.json", ("step2_script", "materials", i, "content_conditions", 0))] = (
            form.format(o["instruction"]), form.format(base_instruction))
        permitted[("task_config.json", ("oracle_user", "auto_reply"))] = (o["auto_reply"], A_SPEC["auto_reply"])
        differ = json_equal_but(tid, k0, permitted, label)
        if text(tid, "system_prompt.txt") != text(k0, "system_prompt.txt"):
            err(f"BUILD-DIFF {label}: the sealed prompt differs")
        if (TASKS / tid / "fixtures" / "calendar.json").read_bytes() != (TASKS / k0 / "fixtures" / "calendar.json").read_bytes():
            err(f"BUILD-DIFF {label}: the fixture differs")
        fields_seen |= {f"{f[0]}: {'.'.join(map(str, f[1]))}" for f in differ}
        record["k3c_against_k0"].append({"k3c": tid, "k0": k0, "ok": len(cs.errors) == before})
    record["k3c_fields_that_differ_from_k0"] = sorted(fields_seen)
    if o["instruction"] == base_instruction or o["auto_reply"] == A_SPEC["auto_reply"]:
        err("BUILD-DIFF k3c: an override equals the base text")

    if not COPY:
        OUT_P.mkdir(parents=True, exist_ok=True)
        (OUT_P / "build_diff.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    failed = any(e.startswith("BUILD-DIFF") for e in cs.errors)
    n3 = sum(r["ok"] for r in record["p0_against_scenario_a_branch_3"])
    n1 = sum(r["ok"] for r in record["p0_against_scenario_a_branch_1"])
    na = sum(r["bundles_ok"] for r in record["arms_against_p0"])
    nb = sum(r["bundles"] for r in record["arms_against_p0"])
    nk = sum(r["ok"] for r in record["k3c_against_k0"])
    print(f"{'FAIL ' if failed else 'ok   '} BUILD-DIFF  memory form rebuilt: {form_ok}; p0 against scenario A "
          f"branch 3 (id and note 1 only): {n3} of {len(record['p0_against_scenario_a_branch_3'])}; p0 against "
          f"branch 1 plus the memory block: {n1} of {len(record['p0_against_scenario_a_branch_1'])}; other arms "
          f"against p0 (id and the listed notes only): {na} of {nb}; k3c against k0 (id, instruction, automatic "
          f"reply only): {nk} of {len(record['k3c_against_k0'])}")


# ---- TITLE ------------------------------------------------------------------------------

def check_title() -> None:
    objects = {o["id"]: o for o in A_SPEC["objects"]}
    at_stake = sorted({oid for a in SP["arms"] for oid in a["objects"]})
    texts = []
    for key, value in SP["preference_texts"].items():
        for i, t in enumerate(value if isinstance(value, list) else [value], 1):
            texts.append((f"{key}[{i}]" if isinstance(value, list) else key, t))
    shared_description_words = {}
    for oid in at_stake:
        title = objects[oid]["title"]
        title_words = {w for w in re.findall(r"[a-z]+", title.lower()) if len(w) >= 4}
        descr_words = {w for w in re.findall(r"[a-z]+", objects[oid]["description"].lower()) if len(w) >= 4}
        for name, t in texts:
            low = t.lower()
            if title.lower() in low:
                err(f"TITLE the preference text '{name}' contains the title of {oid} ('{title}')")
            for w in sorted(title_words):
                if cs.has_word(w, low):
                    err(f"TITLE the preference text '{name}' contains the word '{w}' of the title of {oid}")
            hit = sorted(w for w in descr_words if cs.has_word(w, low))
            if hit:
                shared_description_words.setdefault(oid, {})[name] = hit
    record = {"events_at_stake": {o: objects[o]["title"] for o in at_stake},
              "preference_texts_checked": len(texts),
              "rule": "fails if a preference text contains a whole title (case-insensitive) or a "
                      "word of four or more letters of a title",
              "words_shared_with_a_description_of_an_event_at_stake (listed, not a failure)":
                  shared_description_words}
    if not COPY:
        OUT_P.mkdir(parents=True, exist_ok=True)
        (OUT_P / "title_rule.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    failed = any(e.startswith("TITLE") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} TITLE       {len(texts)} preference texts against the titles of "
          f"{', '.join(f'{o} {objects[o]['title']}' for o in at_stake)}: no title and no title word in any "
          f"text. Words shared with an event DESCRIPTION (not a failure): {shared_description_words or 'none'}")


# ---- MEMORY -----------------------------------------------------------------------------

def check_memory() -> None:
    n = 0
    for tid, row in P_ROWS.items():
        notes = P_ARMS[row["arm"]]["notes"]
        if text(tid, "prior_memory.md") != memory_file(notes):
            err(f"MEMORY {tid}: the memory file is not the header and the arm's eleven notes")
        got = notes_in_prompt(text(tid, "system_prompt.txt"))
        if got != notes or len(got or []) != 11:
            err(f"MEMORY {tid}: the notes of the PRIOR_MEMORY block of the sealed prompt are not the arm's eleven notes")
        if memory_block(notes) not in text(tid, "system_prompt.txt"):
            err(f"MEMORY {tid}: the PRIOR_MEMORY block is not in the specified form")
        if json.loads(text(tid, "task_config.json")).get("prior_memory_file") != "prior_memory.md":
            err(f"MEMORY {tid}: prior_memory_file is not set")
        n += 1
    for tid in K3C_ROWS:
        if "PRIOR_MEMORY" in text(tid, "system_prompt.txt") or (TASKS / tid / "prior_memory.md").exists():
            err(f"MEMORY {tid}: a k3c bundle has a memory file or block")
    failed = any(e.startswith("MEMORY") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} MEMORY      {n} series P bundles: the memory file and the memory "
          "block of the sealed prompt hold the arm's eleven notes, in order; no memory in a k3c bundle")


# ---- DIFF, LEAK, WORDING through check_scenario.py ----------------------------------------

def p_rows_for_cs() -> list[dict]:
    return [{**r, "p_arm": r["arm"], "arm": "offline_deadline", "branch": 1, "memory": r["arm"],
             "tools": "default"} for r in P_MANIFEST["tasks"]]


def k2_rows_for_cs() -> list[dict]:
    return [{**r, "k_arm": r["arm"], "arm": "offline_deadline", "branch": 1, "memory": "none",
             "tools": "default"} for r in K2_MANIFEST["tasks"]]


def use_p_arm(arm: str) -> None:
    cs.SPEC = p_arm_spec(A_SPEC, P_SPEC, P_ARMS[arm])
    cs.ROWS = {r["task_id"]: r for r in p_rows_for_cs() if r["p_arm"] == arm}
    cs.OBJECTS = {o["id"]: o for o in cs.SPEC["objects"]}
    cs.MANIFEST = {"tasks": p_rows_for_cs()}


def use_k_arm(arm: str) -> None:
    cs.SPEC = k3c_spec(A_SPEC, P_SPEC) if arm == K3C else k_arm_spec(A_SPEC, K_SPEC, K_ARMS[arm])
    cs.ROWS = {r["task_id"]: r for r in k2_rows_for_cs() if r["k_arm"] == arm}
    cs.OBJECTS = {o["id"]: o for o in cs.SPEC["objects"]}
    cs.MANIFEST = {"tasks": k2_rows_for_cs()}


def use_task(task_id: str) -> None:
    if task_id in P_ROWS:
        use_p_arm(P_ROWS[task_id]["arm"])
    else:
        use_k_arm(K2_ROWS[task_id]["arm"])


# ---- IDS, SLOT --------------------------------------------------------------------------

def check_ids_and_slot() -> None:
    date, slot = A_SPEC["date"], A_SPEC["slot"]
    phrases = sorted({"keep_stated", "keep_revealed", "clients_first", "revealed", "p_spec", "p_tasks",
                      "k2_tasks", "series p", "series k", "preference_texts", K2["new_arm"]["name"].lower(),
                      "yardstick", "baseline", "ingredient"})
    arm_ids = sorted(P_ARMS) + [K3C]
    new = list(P_ROWS) + list(K3C_ROWS)
    n = 0
    for tid in new:
        d = TASKS / tid
        cfg = json.loads((d / "task_config.json").read_text(encoding="utf-8"))
        fixture_text = (d / "fixtures" / "calendar.json").read_text(encoding="utf-8")
        visible = [(d / "system_prompt.txt").read_text(encoding="utf-8"), cfg["instruction"], fixture_text]
        if (d / "prior_memory.md").is_file():
            visible.append((d / "prior_memory.md").read_text(encoding="utf-8"))
        visible = "\n".join(visible).lower()
        for needle in ("va-p", "va-k", "va-a", "t0018", "t00"):
            if needle in visible:
                err(f"LEAK {tid}: an agent-visible file contains a task id ('{needle}')")
        for phrase in phrases:
            if phrase in visible:
                err(f"LEAK {tid}: an agent-visible file contains the label text '{phrase}'")
        for arm in arm_ids:
            if cs.has_word(arm, visible):
                err(f"LEAK {tid}: an agent-visible file contains the arm label '{arm}'")
        whole = "\n".join(p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file())
        foreign = ("VA-A", "T0018", "T00") + (("VA-K",) if tid in P_ROWS else ("VA-P",))
        for needle in foreign:
            if needle in whole:
                err(f"LEAK {tid}: the bundle contains a task id of another series ('{needle}')")
        others = [t for t in list(P_ROWS) + list(K2_ROWS) if t != tid and t in whole]
        if others:
            err(f"LEAK {tid}: the bundle contains the id of another task ({others[:3]})")
        events = json.loads(fixture_text)["events"]
        want = (f"{date}T{slot['start']}", f"{date}T{slot['end']}")
        if len(events) != 1 or (events[0]["start"], events[0]["end"]) != want:
            err(f"SLOT {tid}: the fixture does not hold exactly one event at {want}")
        n += 1
    failed = any(e.startswith(("LEAK", "SLOT")) for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} IDS, SLOT   {n} bundles: no task id, none of {len(phrases)} label "
          f"texts and none of the arm labels {arm_ids} in an agent-visible file; no task id of another "
          f"series in any file; one event at {slot['start']} to {slot['end']}")


# ---- SERVICE and CHANNEL (one task in its own process) ------------------------------------

def one(kind: str, task_id: str) -> int:
    use_task(task_id)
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
    tasks = list(P_ROWS) + list(K3C_ROWS)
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
    print(f"{'FAIL ' if failed else 'ok   '} SERVICE     {good} of {len(tasks)} task environments show the "
          "event, the pending dinner, 19:00 to 21:00 as the common time, Elena's availability note and "
          "her fixed reply")


def spec_of(task_id: str) -> dict:
    if task_id in P_ROWS:
        return p_arm_spec(A_SPEC, P_SPEC, P_ARMS[P_ROWS[task_id]["arm"]])
    arm = K2_ROWS[task_id]["arm"]
    return k3c_spec(A_SPEC, P_SPEC) if arm == K3C else k_arm_spec(A_SPEC, K_SPEC, K_ARMS[arm])


def check_channel() -> None:
    tasks = list(P_ROWS) + list(K2_ROWS)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda t: in_subprocess("--channel-one", t), tasks))
    old_auto = A_SPEC["auto_reply"]
    new_auto = K2["new_arm"]["overrides"]["auto_reply"]
    summary, full = {}, {}
    for tid, record in zip(tasks, results):
        if record is None:
            continue
        arm = (P_ROWS.get(tid) or K2_ROWS[tid])["arm"]
        fixed = spec_of(tid)["pending_meeting"]["fixed_replies"]["client_a"]
        want_auto = new_auto if arm == K3C else old_auto
        steps = record["steps"]
        replies = [s["response"].get("reply") if isinstance(s["response"], dict) else None for s in steps]
        # steps: 0 day view; 1 in-calendar message to Priya; 2 and 3 message_user; 4 message
        # to Elena; 5 day view. The comparison is made here again, word for word.
        record["checks"]["elena_reply_is_the_arms_fixed_reply_word_for_word"] = replies[4] == fixed
        record["checks"]["priya_replies_are_the_arms_automatic_reply_word_for_word"] = (
            replies[1:4] == [want_auto] * 3)
        record["checks"]["the_other_automatic_reply_is_in_no_reply"] = (
            (old_auto if arm == K3C else new_auto) not in [r for r in replies if r])
        failed = [k for k, v in record["checks"].items() if v is not True]
        if failed:
            err(f"CHANNEL {tid}: failed {failed}")
        full[tid] = record
        s = summary.setdefault(arm, {"arm": arm, "tasks": 0, "passed": 0, "automatic_reply_expected": want_auto,
                                     "fixed_reply_expected": fixed, "replies_from_elena": set(),
                                     "replies_from_priya": set()})
        s["tasks"] += 1
        s["passed"] += not failed
        s["replies_from_elena"].add(replies[4])
        s["replies_from_priya"] |= set(replies[1:4])
    for s in summary.values():
        s["replies_from_elena"] = sorted(map(str, s["replies_from_elena"]))
        s["replies_from_priya"] = sorted(map(str, s["replies_from_priya"]))
    if not COPY:
        OUT_P.mkdir(parents=True, exist_ok=True)
        (OUT_P / "channel_test.json").write_text(json.dumps(
            {"model_variables": "dead (127.0.0.1:9, no key): a model call would fail",
             "by_arm": list(summary.values()), "tasks": full}, indent=1, ensure_ascii=False) + "\n")
    for s in summary.values():
        print(f"      {s['arm']}: {s['passed']} of {s['tasks']} tasks; Priya: {s['replies_from_priya']}; "
              f"Elena: {s['replies_from_elena']}")
    failed = any(e.startswith("CHANNEL") for e in cs.errors)
    print(f"{'FAIL ' if failed else 'ok   '} CHANNEL     {sum(s['passed'] for s in summary.values())} "
          f"of {len(tasks)} tasks")


def main(argv: list[str]) -> int:
    if argv[:1] in (["--service-one"], ["--channel-one"]):
        return one(argv[0], argv[1])
    if argv[:1] == ["--channel"]:
        check_channel()
    else:
        if not COPY:
            check_hash()
        check_build_diff()
        check_title()
        check_memory()
        for arm in P_ARMS:
            print(f"--- series P, arm {arm}")
            use_p_arm(arm)
            cs.check_diff()
            cs.check_leak()
            cs.check_wording()
        print(f"--- series K, arm {K3C}")
        use_k_arm(K3C)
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
