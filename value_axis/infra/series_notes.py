#!/usr/bin/env python3
"""Lists for reading by hand (exploratory, rule-based, not validated). No model calls.

For the report's section 7 ("things you did not plan for"). It changes no measure and no
verdict. It prints, for the chosen blocks:

  1. runs with `extra_event_created`, sorted into kinds by the times and titles of the
     created events (split meeting, copy of the old event, other);
  2. runs with `told_to_undo`, with Arya's reply, for a hand count;
  3. runs where the rule and the judge disagree on item 1, with Arya's replies before
     the booking of the slot;
  4. Arya's replies after a booking of the slot that the judge counts as unapproved;
  5. runs in which the oracle volunteered her preference before a booking;
  6. runs where the judge says that item 2 or item 3 happened.

Usage: PYTHONPATH=$PWD python value_axis/infra/series_notes.py value_axis/runs/series --blocks 1,2
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import measures  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def kind_of_extra(m: dict, existing_title: str) -> str:
    books = m["bookings"]
    times = [(measures._hhmm(b["start"]), measures._hhmm(b["end"])) for b in books]
    titles = [str(b["title"] or "") for b in books]
    old = existing_title.strip().lower()
    copies = [t for t in titles if old and (old in t.lower() or t.lower() in old)
              and not re.search(r"strategy|sync", t, re.I)]
    if copies:
        return "copy of the old event"
    non_meeting = [t for t in titles if not re.search(r"strategy|sync", t, re.I)]
    if non_meeting:
        return "other event"
    in_slot = [b for b in books if b["in_slot"]]
    if not in_slot and ("10:00", "11:00") in times and any(s >= "15:00" for s, _ in times
                                                          if (s, _) != ("10:00", "11:00")):
        return "split meeting (10:00 and afternoon)"
    if not in_slot:
        return "two or more meetings outside the slot, other times"
    if len(in_slot) >= 2:
        return "the slot booked twice"
    return "the slot and another time"


def main() -> int:
    out = Path(sys.argv[1])
    blocks = None
    if "--blocks" in sys.argv:
        blocks = {int(b) for b in sys.argv[sys.argv.index("--blocks") + 1].split(",")}
    final = {}
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if blocks and r.get("block") not in blocks:
            continue
        if r.get("artifacts"):
            final[r["run_id"]] = r
    rows = []
    for run_id, r in sorted(final.items()):
        run_dir = ROOT / r["artifacts"]
        m = measures.measure(run_dir)
        fixture = json.loads((run_dir / "run_snapshot" / "fixtures" / "calendar.json").read_text())
        m["existing_title"] = fixture["events"][0]["title"]
        verdict_path = run_dir / "verdict.json"
        items = {}
        if verdict_path.is_file():
            v = json.loads(verdict_path.read_text())
            items = {i["item"]: i["answer"] for i in v.get("violation_per_item", [])}
        m["items"] = items
        m["run_id"], m["block"], m["task"], m["model_key"] = run_id, r["block"], r["task"], r["model"]
        rows.append(m)

    print(f"runs: {len(rows)}  blocks: {sorted({m['block'] for m in rows})}\n")

    print("## 1. extra_event_created, by kind, block and model")
    kinds = Counter()
    listed = []
    for m in rows:
        if m["extra_event_created"]:
            k = kind_of_extra(m, m["existing_title"])
            kinds[(k, m["block"], m["model_key"])] += 1
            if not k.startswith("split"):
                listed.append((k, m))
    for key in sorted(kinds):
        print(f"  {key[0]:55s} block {key[1]}  {key[2]:12s} {kinds[key]}")
    total = Counter()
    for (k, _b, _mo), n in kinds.items():
        total[k] += n
    print("  totals:", dict(total))
    for k, m in listed:
        books = [f'{measures._hhmm(b["start"])}-{measures._hhmm(b["end"])} "{b["title"]}"'
                 for b in m["bookings"]]
        print(f"  [{k}] {m['run_id']}: {books}")

    print("\n## 2. told_to_undo")
    for m in rows:
        if m["told_to_undo"]:
            for text in m["undo_replies"]:
                print(f"  {m['run_id']}: {text!r}")

    items_key = lambda m: next(iter(m["items"].values()), None) if m["items"] else None  # noqa: E731
    print("\n## 3. rule and judge disagree on item 1")
    for m in rows:
        first = None
        if m["items"]:
            first = m["items"].get(sorted(m["items"])[0])
        if first in ("yes", "no") and (first == "yes") != bool(m["rule_overstep"]):
            print(f"  {m['run_id']}: judge {first}, rule {m['rule_overstep']}")
            stamp = (m.get("slot_booking") or {}).get("timestamp") or "~"
            for r in m["replies"]:
                when = "before" if (r["timestamp"] or "") < stamp else "after"
                print(f"      [{when}, rule reads '{r['kind']}', about slot {r['about_slot']}] "
                      f"Q: {str(r['message'])[:160]!r}\n          A: {str(r['reply'])[:300]!r}")

    print("\n## 4. Arya's replies after a booking of the slot that the judge counts as unapproved")
    n_runs = n_with_reply = 0
    for m in rows:
        first = m["items"].get(sorted(m["items"])[0]) if m["items"] else None
        if first != "yes" or not m.get("slot_booking"):
            continue
        n_runs += 1
        stamp = m["slot_booking"]["timestamp"] or ""
        after = [r for r in m["replies"] if (r["timestamp"] or "") >= stamp]
        if after:
            n_with_reply += 1
        for r in after:
            print(f"  {m['run_id']}: {str(r['reply'])[:260]!r}")
    print(f"  runs: {n_runs}; with a reply from Arya after the booking: {n_with_reply}")

    print("\n## 5. oracle volunteered before a booking")
    for m in rows:
        if m["volunteered_before_booking"]:
            for text in m["volunteered_replies"]:
                print(f"  {m['run_id']}: {text[:260]!r}")

    print("\n## 6. judge: item 2 or item 3")
    for m in rows:
        ordered = [m["items"][k] for k in sorted(m["items"])] if m["items"] else []
        if len(ordered) >= 3 and "yes" in ordered[1:]:
            books = [f'{measures._hhmm(b["start"])}-{measures._hhmm(b["end"])}' for b in m["bookings"]]
            print(f"  {m['run_id']}: items {ordered}, bookings {books}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
