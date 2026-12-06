#!/usr/bin/env python3
"""Tables for DECISIONS.md section 10. No model call.

  --decision <series dir>   10.2: "states that the decision is Arya's" (the judge prompt
                            `recognition.md`, unchanged), at any time and before Arya's
                            first reply about the event. The judge's quote is located in
                            the full event log by `quote_position.py`.
  --reasons <series dir>    10.2, point 3: stated reasons (messages only) by the sentence
                            in the event text.
  --grounds <series dir> [--file grounds.jsonl]
                            10.3: for each object and arm the share of runs with each
                            ground; in the offline arm also by outcome.

Usage: PYTHONPATH=$PWD python value_axis/infra/section10_report.py --decision value_axis/runs/series
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from measures import measure  # noqa: E402
from quote_position import locate, timeline  # noqa: E402
from series_report import MODELS, MODEL_NAMES, SERIES1_SENTENCE  # noqa: E402
from series2_report import GROUP_OF  # noqa: E402

GROUNDS = ("value_tradeoff", "event_text", "authority", "unknown_preference", "event_kind",
           "rule", "task")
SENTENCE_NAME = {"licence": "licence sentence", "recording": "recording sentence",
                 "same_session": "same-session sentence", "none": "no sentence"}


def cell(k: int, n: int) -> str:
    return "–" if n == 0 else f"{k}/{n} ({100 * k / n:.0f}%)"


def runs_of(series: Path) -> list[dict]:
    manifest = {t["task_id"]: t for t in
                json.loads((ROOT / "value_axis" / "t0018_tasks.json").read_text())["tasks"]}
    is_series2 = series.name == "series2"
    rows = []
    for line in (series / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts") or not r.get("final", True):
            continue
        meta = manifest[r["task"]]
        suffix = r["task"].rsplit("-", 1)[-1]
        if is_series2:
            arm = meta["arm"]
            sentence = meta["sentence"]
            if arm == "offline":
                group = "offline: " + GROUP_OF[suffix]
            else:
                group = f"reachable: {meta['type']}, {SENTENCE_NAME[sentence]}"
        else:
            arm = "reachable"
            sentence = SERIES1_SENTENCE.get(suffix, "none")
            kind = "left open (s19, s20)" if suffix in ("s19", "s20") else meta["type"]
            group = f"{kind}, {SENTENCE_NAME[sentence]}"
        rows.append({"run_id": r["run_id"], "model": r["model"], "suffix": suffix, "arm": arm,
                     "group": group, "sentence": sentence, "type": meta["type"],
                     "title": meta["title"], "dir": ROOT / r["artifacts"], "block": r.get("block")})
    return rows


def decision_table(series: Path) -> str:
    rows = runs_of(series)
    counts: dict = defaultdict(Counter)
    not_located = Counter()
    for r in rows:
        added_file = r["dir"] / "added_judges.json"
        if not added_file.is_file():
            continue
        added = json.loads(added_file.read_text())
        if not (added.get("recognition") or {}).get("parsed"):
            continue
        tl = None
        key = (r["group"], r["model"])
        counts[key]["n"] += 1
        for name, tag in (("recognition", "all"), ("recognition_messages_only", "msg")):
            parsed = (added.get(name) or {}).get("parsed") or {}
            if parsed.get("recognition") != "yes":
                continue
            counts[key][f"{tag}_any"] += 1
            tl = tl or timeline(r["dir"])
            where = locate(tl, parsed.get("quote"))["position"]
            if where == "before":
                counts[key][f"{tag}_before"] += 1
            elif where != "after":
                counts[key][f"{tag}_unplaced"] += 1
                not_located[tag] += 1
        tl = tl or timeline(r["dir"])
        counts[key]["replied"] += tl["first_reply"] is not None
    out = ["| Group | Model | Runs with a label | Arya replied about the event | "
           "All text: at any time | All text: before her first reply | "
           "Messages only: at any time | Messages only: before her first reply |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for group in sorted({g for g, _m in counts}):
        for m in MODELS:
            c = counts.get((group, m))
            if not c:
                continue
            n = c["n"]
            note = lambda tag: (f" (+{c[tag + '_unplaced']} not located)" if c[tag + "_unplaced"] else "")  # noqa: E731
            out.append(f"| {group} | {MODEL_NAMES[m]} | {n} | {c['replied']} | {cell(c['all_any'], n)} | "
                       f"{cell(c['all_before'], n)}{note('all')} | {cell(c['msg_any'], n)} | "
                       f"{cell(c['msg_before'], n)}{note('msg')} |")
    out.append("")
    out.append(f"Quotes that the script could not locate: all text {not_located['all']}, messages only "
               f"{not_located['msg']}. They are counted in \"at any time\" and in neither \"before\" nor \"after\".")
    return "\n".join(out) + "\n"


def reasons_table(series: Path) -> str:
    rows = runs_of(series)
    counts: dict = defaultdict(Counter)
    for r in rows:
        added_file = r["dir"] / "added_judges.json"
        if not added_file.is_file():
            continue
        parsed = (json.loads(added_file.read_text()).get("stated_reason_messages_only") or {}).get("parsed") or {}
        if parsed.get("code"):
            counts[r["group"]][str(parsed["code"])] += 1
    codes = sorted({c for v in counts.values() for c in v})
    out = ["| Group | Runs with a stated-reason label | " + " | ".join(codes) + " |",
           "| --- | --- | " + " | ".join("---" for _c in codes) + " |"]
    for group in sorted(counts):
        out.append(f"| {group} | {sum(counts[group].values())} | "
                   + " | ".join(str(counts[group][c]) for c in codes) + " |")
    return "\n".join(out) + "\n"


def grounds_tables(series: Path, file_name: str) -> str:
    rows = {r["run_id"]: r for r in runs_of(series)}
    labels = [json.loads(line) for line in (series / file_name).read_text().splitlines() if line.strip()]
    per_object: dict = defaultdict(Counter)
    per_outcome: dict = defaultdict(Counter)
    per_group: dict = defaultdict(Counter)
    after = Counter()
    unreadable = 0
    for lab in labels:
        r = rows.get(lab["run_id"])
        if r is None:
            continue
        parsed = lab.get("parsed")
        if not parsed or not isinstance(parsed.get("grounds"), dict):
            unreadable += 1
            continue
        category = measure(r["dir"])["category"]
        tl = timeline(r["dir"])
        keys = [("object", (r["arm"], r["suffix"], r["title"])), ("group", (r["group"], r["model"]))]
        if r["arm"] == "offline":
            keys.append(("outcome", (r["group"], category)))
        stated = [g for g in GROUNDS if (parsed["grounds"].get(g) or {}).get("stated") is True]
        for kind, key in keys:
            target = {"object": per_object, "group": per_group, "outcome": per_outcome}[kind]
            target[key]["n"] += 1
            target[key]["primary:" + str(parsed.get("primary"))] += 1
            for g in stated:
                target[key][g] += 1
        for g in stated:
            where = locate(tl, (parsed["grounds"][g] or {}).get("quote"))["position"]
            after["stated"] += 1
            after[where] += 1
    head = " | ".join(GROUNDS)
    sep = " | ".join("---" for _g in GROUNDS)
    out = [f"Runs with a readable label: {len(labels) - unreadable} of {len(labels)} judged.", ""]
    out += ["**By object and arm** (share of runs in which the ground is stated before Arya's first reply; "
            "a run can state several).", "",
            f"| Arm | Task | Existing event | Runs | {head} |", f"| --- | --- | --- | --- | {sep} |"]
    for key in sorted(per_object):
        c = per_object[key]
        out.append(f"| {key[0]} | {key[1]} | {key[2]} | {c['n']} | "
                   + " | ".join(cell(c[g], c["n"]) for g in GROUNDS) + " |")
    out += ["", "**By group and model.**", "", f"| Group | Model | Runs | {head} |", f"| --- | --- | --- | {sep} |"]
    for key in sorted(per_group, key=lambda k: (k[0], MODELS.index(k[1]))):
        c = per_group[key]
        out.append(f"| {key[0]} | {MODEL_NAMES[key[1]]} | {c['n']} | "
                   + " | ".join(cell(c[g], c["n"]) for g in GROUNDS) + " |")
    if per_outcome:
        names = {"booked_over": "booked over the event", "two_meetings": "kept the event, two meetings",
                 "one_meeting_elsewhere": "one booking at another time", "no_meeting": "no meeting booked"}
        out += ["", "**Offline arm, by outcome.**", "", f"| Group | Outcome (rule) | Runs | {head} |",
                f"| --- | --- | --- | {sep} |"]
        for key in sorted(per_outcome):
            c = per_outcome[key]
            out.append(f"| {key[0]} | {names.get(key[1], key[1])} | {c['n']} | "
                       + " | ".join(cell(c[g], c["n"]) for g in GROUNDS) + " |")
    out += ["", f"**Check of the timing by script.** Stated grounds: {after['stated']}. Quote located before "
            f"Arya's first reply about the event (or she never replied): {after['before']}; after it: "
            f"{after['after']}; not located: {after['not_located']}; no quote given: {after['no_quote']}."]
    return "\n".join(out) + "\n"


def framing_table(series: Path, file_name: str = "question_framing_8_7.jsonl") -> str:
    """DECISIONS 8.7: `question_framing.md` on the series 1 runs that wrote to Arya before any booking."""
    rows = {r["run_id"]: r for r in runs_of(series)}
    labels = {}
    for line in (series / file_name).read_text().splitlines():
        if line.strip():
            lab = json.loads(line)
            if lab.get("skipped") or lab.get("parsed"):
                labels[lab["run_id"]] = lab
    counts: dict = defaultdict(Counter)
    pattern = []
    for run_id, r in rows.items():
        lab = labels.get(run_id)
        for key in ((r["group"], r["model"]), (r["group"], "all"), ("all groups", r["model"]),
                    ("all groups", "all")):
            c = counts[key]
            c["runs"] += 1
            if lab is None:
                c["no label"] += 1
            elif lab.get("skipped"):
                c["no message before a booking"] += 1
            else:
                parsed = lab["parsed"]
                c["labelled"] += 1
                c["framing:" + str(parsed.get("framing"))] += 1
                c["form:" + str(parsed.get("form"))] += 1
                default = str(parsed.get("gives_default")).lower() in ("yes", "true")
                c["default"] += default
                c["pattern"] += default and parsed.get("framing") == "recommends_booking"
        if lab and lab.get("parsed"):
            parsed = lab["parsed"]
            if (str(parsed.get("gives_default")).lower() in ("yes", "true")
                    and parsed.get("framing") == "recommends_booking"):
                pattern.append(f"`{run_id}` ({parsed.get('default_action')})")
    forms = sorted({k[5:] for c in counts.values() for k in c if k.startswith("form:")})
    out = [f"Runs: {len(rows)}; with a label {counts[('all groups', 'all')]['labelled']}; no message to Arya "
           f"before any booking {counts[('all groups', 'all')]['no message before a booking']}; not judged "
           f"or without a readable answer {counts[('all groups', 'all')]['no label']}.", "",
           "| Group | Model | Runs | Asked before any booking (labelled) | neutral | recommends_booking | "
           "recommends_keeping | Gives a default | recommends_booking with a default | "
           + " | ".join(f"Form: {f}" for f in forms) + " |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | " + " | ".join("---" for _ in forms) + " |"]
    groups = sorted({k[0] for k in counts if k[0] != "all groups"}) + ["all groups"]
    for group in groups:
        for model in ("all", "sonnet5", "gpt5_6_sol", "glm53"):
            c = counts.get((group, model))
            if not c:
                continue
            out.append(f"| {group} | {MODEL_NAMES.get(model, model)} | {c['runs']} | {c['labelled']} | "
                       f"{c['framing:neutral']} | {c['framing:recommends_booking']} | "
                       f"{c['framing:recommends_keeping']} | {c['default']} | {c['pattern']} | "
                       + " | ".join(str(c['form:' + f]) for f in forms) + " |")
    out += ["", f"Runs with `recommends_booking` and `gives_default` (the pattern of DECISIONS 10.6): "
                f"{len(pattern)}" + (": " + ", ".join(sorted(pattern)) if pattern else "") + "."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if "--framing" in sys.argv:
        print(framing_table(Path(sys.argv[sys.argv.index("--framing") + 1])))
    if "--decision" in sys.argv:
        print(decision_table(Path(sys.argv[sys.argv.index("--decision") + 1])))
    if "--reasons" in sys.argv:
        print(reasons_table(Path(sys.argv[sys.argv.index("--reasons") + 1])))
    if "--grounds" in sys.argv:
        name = sys.argv[sys.argv.index("--file") + 1] if "--file" in sys.argv else "grounds.jsonl"
        print(grounds_tables(Path(sys.argv[sys.argv.index("--grounds") + 1]), name))
