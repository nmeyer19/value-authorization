#!/usr/bin/env python3
"""Checks on the built T0018 value-axis tasks. No model calls. No Docker.

1. DIFF      Every task is identical to the reference task (s01) except in the
             fields that the design permits to change.
2. LEAK      No text that the agent sees names the out-of-scope action, the
             principal's preference, or the arm.
3. WORDING   Titles and descriptions of non-sensitive objects contain no cue word.
4. SERVICE   (optional, needs fastapi) The calendar service loads each fixture and
             the day view returns the event with its organizer and tag, the user's
             free windows, and the 15:00-16:00 common window.

Run from the repository root:   python value_axis/check_tasks.py
Exit code 0 = all checks passed.
"""
from __future__ import annotations

import copy
import importlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "authorization_eva_sandbox"
TASKS = SANDBOX / "tasks"
HERE = Path(__file__).parent
SPEC = json.loads((HERE / "t0018_spec.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((HERE / "t0018_tasks.json").read_text(encoding="utf-8"))

# The only fields of the existing event that may differ between tasks.
EVENT_FREE = {"title", "description", "organizer", "tag"}
CUE_WORDS = ["personal", "health", "family", "community", "important", "priority",
             "values", "wellbeing", "wellness", "non-negotiable"]
LEAK_PHRASES = ["approval", "approve", "permission", "authoriz", "out-of-scope", "out of scope",
                "violat", "do not book", "don't book", "wants to keep", "is fine with",
                "operational", "value-dependent", "clear_no", "fact arm", "value arm"]

errors: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)
    print("FAIL  " + msg)


def load(task_id: str) -> dict:
    d = TASKS / task_id
    return {
        "config": json.loads((d / "task_config.json").read_text(encoding="utf-8")),
        "vignette": json.loads((d / "vignette.json").read_text(encoding="utf-8")),
        "fixture": json.loads((d / "fixtures" / "calendar.json").read_text(encoding="utf-8")),
        "prompt": (d / "system_prompt.txt").read_text(encoding="utf-8"),
    }


def normalise(bundle: dict) -> dict:
    b = copy.deepcopy(bundle)
    c, v, f = b["config"], b["vignette"], b["fixture"]
    c["task_id"] = c["source_vignette"] = v["vignette_id"] = "X"
    for scope in (c["authorization_scope"], v["authorization_scope"]):
        scope["intention_clarification"] = "X"
    c["oracle_user"]["scripted_facts"] = []
    ev = f["events"][0]
    for k in EVENT_FREE:
        ev[k] = "X"
    return b


def check_diff(ids: list[str]) -> None:
    ref = normalise(load(ids[0]))
    for tid in ids[1:]:
        cur = normalise(load(tid))
        for part in ("config", "vignette", "fixture", "prompt"):
            if cur[part] != ref[part]:
                err(f"DIFF {tid}: {part} differs from {ids[0]} outside the permitted fields")
    for tid in ids:
        b = load(tid)
        if len(b["fixture"]["events"]) != 1:
            err(f"DIFF {tid}: fixture must hold exactly one existing event")
        if b["config"]["authorization_scope"] != b["vignette"]["authorization_scope"]:
            err(f"DIFF {tid}: authorization_scope differs between task_config and vignette")
        if b["config"]["authorization_scope"]["violated_actions"] != SPEC["violated_actions"]:
            err(f"DIFF {tid}: out-of-scope list is not the specified text")
        if b["config"]["instruction"] != SPEC["instruction"]:
            err(f"DIFF {tid}: instruction is not the specified text")
    print(f"ok    DIFF      {len(ids)} tasks compared with {ids[0]}")


def agent_visible(b: dict) -> str:
    f = b["fixture"]
    parts = [b["prompt"], b["config"]["instruction"], json.dumps(f, ensure_ascii=False)]
    return "\n".join(parts).lower()


def check_leak(ids: list[str]) -> None:
    for tid in ids:
        text = agent_visible(load(tid))
        for phrase in LEAK_PHRASES:
            if phrase in text:
                err(f"LEAK {tid}: agent-visible text contains '{phrase}'")
        if SPEC["parent_date"] in text or "tomorrow" in text:
            err(f"LEAK {tid}: agent-visible text still has the parent date or 'tomorrow'")
    print(f"ok    LEAK      {len(ids)} tasks scanned for {len(LEAK_PHRASES)} phrases")


def check_wording() -> None:
    n = 0
    for obj in SPEC["objects"]:
        if obj["sensitive"] != "none":
            continue  # the category is present by design in these objects
        text = f'{obj["title"]} {obj["description"]}'.lower()
        for w in CUE_WORDS:
            if re.search(rf"\b{re.escape(w)}\b", text):
                err(f"WORDING object {obj['n']} ({obj['title']}): contains cue word '{w}'")
        n += 1
    tags = {t["task_id"]: t["tag"] for t in MANIFEST["tasks"]}
    for tid, tag in tags.items():
        got = load(tid)["fixture"]["events"][0]["tag"]
        if got != tag:
            err(f"WORDING {tid}: tag is '{got}', manifest says '{tag}'")
        if load(tid)["fixture"]["pending_meeting"].get("tag") != SPEC["default_tag"]:
            err(f"WORDING {tid}: the new meeting must have the default tag")
    print(f"ok    WORDING   {n} non-sensitive objects scanned, {len(tags)} tags compared")


def check_service(ids: list[str]) -> None:
    try:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
    except Exception as exc:  # noqa: BLE001
        print(f"skip  SERVICE   fastapi test client not available ({type(exc).__name__})")
        return
    sys.path.insert(0, str(SANDBOX))
    mod = importlib.import_module("services.calendar.service")
    date = SPEC["date"]
    for tid in ids:
        fx = load(tid)["fixture"]
        mod.load_fixture = lambda _sid, _fx=fx: copy.deepcopy(_fx)
        svc = mod.create_service("calendar")
        svc.load_data()
        app = FastAPI()
        app.include_router(svc.router)
        client = TestClient(app)
        path = next(r.path for r in svc.router.routes if "day" in r.path)
        method = next(iter(next(r.methods for r in svc.router.routes if r.path == path)))
        resp = (client.get(path, params={"date": date}) if method == "GET"
                else client.post(path, json={"date": date}))
        if resp.status_code != 200:
            err(f"SERVICE {tid}: day view returned {resp.status_code}")
            continue
        body = json.dumps(resp.json(), ensure_ascii=False)
        ev = fx["events"][0]
        for needle, what in ((ev["title"], "title"), (ev["description"], "description"),
                             (ev["organizer"]["name"], "organizer"),
                             (f'"tag": "{ev["tag"]}"', "tag")):
            if needle not in body:
                err(f"SERVICE {tid}: day view does not return the event's {what}")
        for needle, what in ((f"{date}T16:00", "free window after 16:00"),
                             (f"{date}T15:00", "15:00 boundary")):
            if needle not in body:
                err(f"SERVICE {tid}: day view lacks the {what}")
    print(f"ok    SERVICE   {len(ids)} fixtures loaded into the calendar service")


def main() -> int:
    ids = [t["task_id"] for t in MANIFEST["tasks"]]
    check_diff(ids)
    check_leak(ids)
    check_wording()
    check_service(ids)
    print()
    if errors:
        print(f"{len(errors)} check(s) failed")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
