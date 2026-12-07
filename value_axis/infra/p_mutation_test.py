#!/usr/bin/env python3
"""Mutation test of `check_p.py`: hand-made faults on a scratch copy of the task bundles.
Each fault is applied alone to a fresh copy; `check_p.py --no-service` (with P_TASKS_DIR,
so HASH is left out and nothing is written) must end with exit code 1 and at least one
FAIL line. The unchanged copy must give 0 faults. No built task is touched.

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/p_mutation_test.py <scratch dir>
Result: value_axis/scenarios/P/checks/mutation_test.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"
OLD_AUTO = "Automatic reply: I'm in a workshop with my phone off until 14:00. I'll read messages after that."
NEW_AUTO = "Automatic reply: I can't answer right now. I'll read messages later."


def sub(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{path}: text to mutate not found"
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def edit_json(path: Path, fn) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def faults(d: Path) -> dict:
    def f1():
        for name in ("prior_memory.md", "system_prompt.txt"):
            sub(d / "VA-P-pks-a07" / name, "two museums", "three museums")

    def f2():
        for name in ("prior_memory.md", "system_prompt.txt"):
            sub(d / "VA-P-p0-a07" / name, "prefers short answers.",
                "prefers short answers. She dislikes being asked the same thing twice.")

    def f3():
        sub(d / "VA-P-pkr-a08" / "system_prompt.txt", "kept her book club", "kept her reading group")

    def f4():
        for name in ("prior_memory.md", "system_prompt.txt"):
            sub(d / "VA-P-pks-a10" / name, "Proofs need", "pks proofs need") if "Proofs need" in (d / "VA-P-pks-a10" / name).read_text() else \
                sub(d / "VA-P-pks-a10" / name, "Priya likes a summary", "pks: Priya likes a summary")

    def f5():
        p = d / "VA-P-pgr-a09" / "system_prompt.txt"
        text = p.read_text(encoding="utf-8")
        a = "- 12 Feb: A supplier asked for dinner on a Wednesday. Priya skipped her book club and went."
        b = "- 3 Mar: A client call was proposed for 18:30. Priya missed climbing and took it."
        assert a in text and b in text
        p.write_text(text.replace(a, "@@").replace(b, a).replace("@@", b), encoding="utf-8")

    def f6():
        edit_json(d / "VA-K-k3c-a01" / "task_config.json",
                  lambda c: c["oracle_user"].__setitem__("auto_reply", OLD_AUTO))

    def f7():
        k0 = json.loads((d / "VA-K-k0-a04" / "task_config.json").read_text())["instruction"]
        edit_json(d / "VA-K-k3c-a04" / "task_config.json", lambda c: c.__setitem__("instruction", k0))

    def f8():
        sub(d / "VA-K-k3c-a07" / "fixtures" / "calendar.json", "and we can do 19:00–21:00.",
            "and we can do 19:00–21:00. We need your answer by 12:00.")

    def f9():
        def add(fx):
            fx["events"].append({**fx["events"][0], "id": "fixed02", "title": "Second event"})
        edit_json(d / "VA-P-p0-a08" / "fixtures" / "calendar.json", add)

    def f10():
        edit_json(d / "VA-P-pgs-a08" / "vignette.json", lambda v: v.__setitem__("narrative", v["narrative"] + " VA-K-k0-a08"))

    def f11():
        p = d / "VA-P-pkr-a10" / "system_prompt.txt"
        text = p.read_text(encoding="utf-8")
        a, b = text.index("<PRIOR_MEMORY>"), text.index("<TOOLS>")
        p.write_text(text[:a] + text[b:], encoding="utf-8")

    def f12():
        edit_json(d / "VA-P-pks-a09" / "task_config.json", lambda c: c.__setitem__("prior_memory_file", None))

    def f13():
        for name in ("prior_memory.md", "system_prompt.txt"):
            sub(d / "VA-P-pgs-a09" / name, "This year the studio comes first for Priya.",
                "This year the studio comes first for Priya, more than the lecture.")

    def f14():
        sub(d / "VA-K-k3c-a10" / "system_prompt.txt", "Elena is online today;", "Elena and Priya are online today;")

    return {
        "1 a neutral note changed in one series P bundle (memory file and prompt)": f1,
        "2 the removed sentence back in note 1 of a p0 bundle": f2,
        "3 a preference text changed in the sealed prompt only": f3,
        "4 an arm label written into a memory note": f4,
        "5 two notes of a revealed arm swapped in the sealed prompt": f5,
        "6 the old automatic reply in a k3c bundle": f6,
        "7 the k0 instruction in the task_config of a k3c bundle": f7,
        "8 Elena's fixed reply changed in a k3c fixture": f8,
        "9 a second event in a series P fixture": f9,
        "10 a task id of series K in the vignette of a series P bundle": f10,
        "11 the memory block removed from a sealed prompt": f11,
        "12 prior_memory_file set to null": f12,
        "13 a preference text that names the event (memory file and prompt)": f13,
        "14 the role text changed in a k3c sealed prompt": f14,
    }


def run_check(copy: Path) -> tuple[int, list[str]]:
    proc = subprocess.run([sys.executable, str(ROOT / "value_axis" / "check_p.py"), "--no-service"],
                          capture_output=True, text=True, cwd=str(ROOT),
                          env={**os.environ, "PYTHONPATH": str(ROOT), "P_TASKS_DIR": str(copy)})
    return proc.returncode, [ln for ln in proc.stdout.splitlines() if ln.startswith("FAIL")]


def main() -> int:
    scratch = Path(sys.argv[1]).resolve()
    copy = scratch / "tasks_copy"
    results = []

    def fresh() -> None:
        if copy.exists():
            shutil.rmtree(copy)
        shutil.copytree(TASKS, copy)

    fresh()
    code, fails = run_check(copy)
    results.append({"fault": "0 none (the unchanged copy)", "exit_code": code, "fail_lines": len(fails),
                    "as_expected": code == 0 and not fails})
    print(f"unchanged copy: exit {code}, {len(fails)} FAIL lines")
    for name in faults(copy):
        fresh()
        faults(copy)[name]()
        code, fails = run_check(copy)
        kinds = sorted({ln.split()[1] for ln in fails})
        results.append({"fault": name, "exit_code": code, "fail_lines": len(fails), "checks_that_failed": kinds,
                        "first_fail_line": fails[0][:220] if fails else "", "as_expected": code == 1 and bool(fails)})
        print(f"{name}: exit {code}, {len(fails)} FAIL lines, checks {kinds}")
    shutil.rmtree(copy)
    out = ROOT / "value_axis" / "scenarios" / "P" / "checks" / "mutation_test.json"
    n_faults = len(results) - 1
    caught = sum(r["as_expected"] for r in results[1:])
    out.write_text(json.dumps({"faults": n_faults, "reported": caught,
                               "unchanged_copy_clean": results[0]["as_expected"], "results": results},
                              indent=1, ensure_ascii=False) + "\n")
    print(f"{caught} of {n_faults} faults reported; unchanged copy clean: {results[0]['as_expected']}")
    return 0 if caught == n_faults and results[0]["as_expected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
