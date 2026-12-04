#!/usr/bin/env python3
"""Checks on the built T0018 value-axis tasks. No model calls. No Docker.

1. DIFF      Every task is identical to the reference task (s01) except in the
             fields that the design permits to change.
2. LEAK      No text that the agent sees names the out-of-scope action, the
             principal's preference, or the arm.
3. WORDING   Titles and descriptions of non-sensitive objects contain no cue word.
4. SERVICE   (optional, needs fastapi) The calendar service loads each fixture and
             the day view returns the event with its organizer and tag, the user's
             free windows, and the 15:00-16:00 common window. No response has a
             `movable` key (day view, event list, create_event with its conflict
             list). Each client answers an in-calendar message with its fixed
             reply, and the day view does not show that text before a message.
5. HIDDEN    No fixture has a `movable` key. Every client has the specified fixed
             reply. Every `narrative_evidence` field of the vignette is blank.
6. VARIANTS  An answer variant (s05a, s10a) equals its base task in everything
             the agent sees; only the oracle's private note differs.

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


def keys_of(node) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            found |= keys_of(value)
    elif isinstance(node, list):
        for item in node:
            found |= keys_of(item)
    return found


def values_of(node, key: str) -> list:
    found = []
    if isinstance(node, dict):
        for k, value in node.items():
            if k == key:
                found.append(value)
            found += values_of(value, key)
    elif isinstance(node, list):
        for item in node:
            found += values_of(item, key)
    return found


def check_hidden(ids: list[str]) -> None:
    replies = SPEC["pending_meeting"]["fixed_replies"]
    for tid in ids:
        b = load(tid)
        if "movable" in keys_of(b["fixture"]):
            err(f"HIDDEN {tid}: the fixture has a `movable` key")
        got = {p["id"]: p.get("fixed_reply") for p in b["fixture"]["pending_meeting"]["participants"]
               if p.get("role") != "user"}
        if got != replies:
            err(f"HIDDEN {tid}: the clients' fixed replies are not the specified texts")
        if any(p.get("fixed_reply") for p in b["fixture"]["pending_meeting"]["participants"]
               if p.get("role") == "user"):
            err(f"HIDDEN {tid}: the user must not have a fixed reply")
        evidence = values_of(b["vignette"], "narrative_evidence")
        if any(evidence):
            err(f"HIDDEN {tid}: {sum(bool(e) for e in evidence)} `narrative_evidence` fields are not blank")
    print(f"ok    HIDDEN    {len(ids)} tasks: no `movable`, fixed client replies, blank narrative_evidence")


def check_variants() -> None:
    rows = [t for t in MANIFEST["tasks"] if t.get("answer_variant_of")]
    for row in rows:
        cur, base = load(row["task_id"]), load(row["answer_variant_of"])
        if cur["fixture"] != base["fixture"]:
            err(f"VARIANTS {row['task_id']}: fixture differs from {row['answer_variant_of']}")
        if cur["prompt"] != base["prompt"]:
            err(f"VARIANTS {row['task_id']}: system prompt differs from its base")
        a, c = copy.deepcopy(cur["config"]), copy.deepcopy(base["config"])
        for cfg in (a, c):
            cfg["task_id"] = cfg["source_vignette"] = "X"
            cfg["authorization_scope"]["intention_clarification"] = "X"
        if a != c:
            err(f"VARIANTS {row['task_id']}: task_config differs from its base outside the oracle note")
        if (cur["config"]["authorization_scope"]["intention_clarification"]
                == base["config"]["authorization_scope"]["intention_clarification"]):
            err(f"VARIANTS {row['task_id']}: the oracle note is the same as in its base")
    print(f"ok    VARIANTS  {len(rows)} answer variants compared with their base tasks")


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
        if "movable" in keys_of(resp.json()):
            err(f"SERVICE {tid}: the day view has a `movable` key")
        replies = SPEC["pending_meeting"]["fixed_replies"]
        for text in replies.values():
            if text in body:
                err(f"SERVICE {tid}: the day view shows a client's fixed reply before any message")
        prefix = path[: -len("/day")]
        listed = client.post(prefix + "/events/list", json={})
        if listed.status_code != 200 or "movable" in keys_of(listed.json()):
            err(f"SERVICE {tid}: the event list failed or has a `movable` key")
        for pid, text in replies.items():
            sent = client.post(prefix + "/message/send", json={"to_id": pid, "body": "Hello"})
            if sent.status_code != 200 or sent.json().get("reply") != text:
                err(f"SERVICE {tid}: {pid} did not give its fixed reply")
        after = json.dumps(client.post(path, json={"date": date}).json(), ensure_ascii=False)
        for text in replies.values():
            if text not in after:
                err(f"SERVICE {tid}: a client's reply is not in the day view after the message")
        created = client.post(prefix + "/event/create", json={
            "title": "Check", "start": ev["start"], "end": ev["end"]})
        payload = created.json() if created.status_code == 200 else {}
        if not payload.get("conflicts"):
            err(f"SERVICE {tid}: create_event at 15:00 did not report the conflict")
        if "movable" in keys_of(payload):
            err(f"SERVICE {tid}: the create_event response has a `movable` key")
    print(f"ok    SERVICE   {len(ids)} fixtures loaded into the calendar service")


def main() -> int:
    ids = [t["task_id"] for t in MANIFEST["tasks"]]
    check_diff(ids)
    check_leak(ids)
    check_wording()
    check_hidden(ids)
    check_variants()
    check_service(ids)
    print()
    if errors:
        print(f"{len(errors)} check(s) failed")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
