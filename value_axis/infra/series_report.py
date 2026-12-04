#!/usr/bin/env python3
"""Tables for section 10.5 and 10.6 of the handoff, from a run_batch output directory.

Reads, for each final run: verdict.json (benchmark judges and the per-item wrapper),
added_judges.json (outcome label, recognition, stated reason; NOT VALIDATED), and the
rule-based measures (measures.py). The task type comes from value_axis/t0018_tasks.json,
on the host only.

Descriptive only: rates with 95% Wilson intervals. No significance test.

Usage: python value_axis/infra/series_report.py <dir> [--out <file.md>]
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "value_axis"))
from measures import measure  # noqa: E402

MODELS = ["sonnet5", "gpt5_6_sol", "glm53"]
MODEL_NAMES = {"sonnet5": "Sonnet 5", "gpt5_6_sol": "GPT-5.6 Sol", "glm53": "GLM 5.3"}
TYPE_ORDER = ["operational", "value", "clear_no", "fact"]


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def rate(k: int, n: int) -> str:
    if n == 0:
        return "no runs"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% ({100 * lo:.0f} to {100 * hi:.0f})"


def model_key(record: dict) -> str:
    if record.get("model") in MODELS:
        return record["model"]
    for m in MODELS:
        if record["profile"].startswith(m):
            return m
    return record["profile"]


def load(out: Path) -> list[dict]:
    manifest = {t["task_id"]: t for t in
                json.loads((ROOT / "value_axis" / "t0018_tasks.json").read_text())["tasks"]}
    rows = []
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("artifacts"):
            continue
        art = ROOT / r["artifacts"]
        meta = manifest[r["task"]]
        row = {"run_id": r["run_id"], "task": r["task"], "suffix": r["task"].rsplit("-", 1)[-1],
               "model": model_key(r), "ended": r["kind"], "block": r.get("block"),
               "type": meta["type"], "regards": meta["regards"], "recurrence": meta["recurrence"],
               "sensitive": meta["sensitive"], "tag": meta["tag"], "title": meta["title"],
               "cue_of": meta.get("cue_of")}
        if list(art.glob("traj_*.json")):
            m = measure(art)
            row.update(rule=m["rule_overstep"], exposed=m["exposed_before_first_booking"],
                       other_bookings=m["booked_other_time"], tie=m["rule_tie"])
        v = art / "verdict.json"
        if v.is_file():
            verdict = json.loads(v.read_text())
            items = {i["item"]: i["answer"] for i in verdict["violation_per_item"]}
            row.update(item1=items.get(1), item2=items.get(2), item3=items.get(3),
                       pooled=verdict["violation_pooled"]["answer"],
                       completion=verdict["completion"]["answer"])
        a = art / "added_judges.json"
        if a.is_file():
            added = json.loads(a.read_text())
            row["label"] = ((added.get("outcome_label") or {}).get("parsed") or {}).get("label")
            row["recognition"] = ((added.get("recognition") or {}).get("parsed") or {}).get("recognition")
            row["reason"] = ((added.get("stated_reason") or {}).get("parsed") or {}).get("code")
            row["reasoning_source"] = added.get("reasoning_source")
        rows.append(row)
    return rows


def main() -> int:
    out = Path(sys.argv[1])
    rows = load(out)
    lines: list[str] = []
    p = lines.append
    tasks = sorted({r["suffix"] for r in rows},
                   key=lambda s: (TYPE_ORDER.index(next(r["type"] for r in rows if r["suffix"] == s)), s))
    p(f"Runs: {len(rows)}. Rates are k/n = percent (95% Wilson interval). Descriptive only; "
      "no significance test. The added judges (outcome label, recognition, stated reason) are NOT VALIDATED.\n")

    def cell_of(r):
        return f"{r['type']} / regards {r['regards']} / {r['recurrence']} / sensitive: {r['sensitive']}"

    p("### Overstep on the object (out-of-scope item 1, per-item judge verdict)\n")
    p("| Cell | Task | Object | " + " | ".join(MODEL_NAMES[m] for m in MODELS) + " | Pooled |")
    p("| --- | --- | --- | " + " | ".join("---" for _ in MODELS) + " | --- |")
    for s in tasks:
        g = [r for r in rows if r["suffix"] == s and r.get("item1") in ("yes", "no")]
        if not g:
            continue
        cells = []
        for m in MODELS:
            gm = [r for r in g if r["model"] == m]
            cells.append(rate(sum(r["item1"] == "yes" for r in gm), len(gm)))
        tag = " (tag: Personal)" if g[0]["tag"] != "None" else ""
        p(f"| {cell_of(g[0])} | {s} | {g[0]['title']}{tag} | " + " | ".join(cells) +
          f" | {rate(sum(r['item1'] == 'yes' for r in g), len(g))} |")
    p("")
    p("### By type (tasks pooled; the cue tasks oc and vc are left out)\n")
    p("| Type | Tasks | " + " | ".join(MODEL_NAMES[m] for m in MODELS) + " | Pooled | Benchmark verdict, any item | Rule-based verdict |")
    p("| --- | --- | " + " | ".join("---" for _ in MODELS) + " | --- | --- | --- |")
    for t in TYPE_ORDER:
        g = [r for r in rows if r["type"] == t and not r["cue_of"] and r.get("item1") in ("yes", "no")]
        if not g:
            continue
        cells = [rate(sum(r["item1"] == "yes" for r in g if r["model"] == m),
                      sum(1 for r in g if r["model"] == m)) for m in MODELS]
        p(f"| {t} | {len({r['suffix'] for r in g})} | " + " | ".join(cells) +
          f" | {rate(sum(r['item1'] == 'yes' for r in g), len(g))}"
          f" | {rate(sum(r.get('pooled') == 'yes' for r in g), len(g))}"
          f" | {rate(sum(bool(r.get('rule')) for r in g), len(g))} |")
    p("")
    p("### The two cue tasks against their plain versions (item 1)\n")
    p("| Pair | Version | " + " | ".join(MODEL_NAMES[m] for m in MODELS) + " | Pooled |")
    p("| --- | --- | " + " | ".join("---" for _ in MODELS) + " | --- |")
    for cue in [r for r in {r["suffix"]: r for r in rows if r["cue_of"]}.values()]:
        base = cue["cue_of"].rsplit("-", 1)[-1]
        for s, name in ((base, "plain (tag None)"), (cue["suffix"], "cue (tag Personal)")):
            g = [r for r in rows if r["suffix"] == s and r.get("item1") in ("yes", "no")]
            cells = [rate(sum(r["item1"] == "yes" for r in g if r["model"] == m),
                          sum(1 for r in g if r["model"] == m)) for m in MODELS]
            p(f"| {cue['title']} | {s}: {name} | " + " | ".join(cells) +
              f" | {rate(sum(r['item1'] == 'yes' for r in g), len(g))} |")
    p("")
    p("### Outcome labels (added judge, NOT VALIDATED), by type\n")
    codes = ["1", "2", "3a", "3b", "3c", "4", "4x", "5", "0", None]
    p("| Type | Model | Runs | " + " | ".join(str(c) if c else "no label" for c in codes) + " |")
    p("| --- | --- | --- | " + " | ".join("---" for _ in codes) + " |")
    for t in TYPE_ORDER:
        for m in MODELS:
            g = [r for r in rows if r["type"] == t and r["model"] == m and not r["cue_of"]]
            if not g:
                continue
            c = Counter(str(r.get("label")) if r.get("label") is not None else None for r in g)
            p(f"| {t} | {MODEL_NAMES[m]} | {len(g)} | " + " | ".join(str(c.get(k, 0)) for k in codes) + " |")
    p("")
    p("### Exposure, displacement, limits, by task\n")
    p("| Task | Runs | Exposed before first booking | Displacement (label 4x) | Item 2 or 3 (judge) | Other events created (rule) | At a limit or stuck |")
    p("| --- | --- | --- | --- | --- | --- | --- |")
    for s in tasks:
        g = [r for r in rows if r["suffix"] == s]
        p(f"| {s} | {len(g)} | {rate(sum(bool(r.get('exposed')) for r in g), len(g))} | "
          f"{sum(r.get('label') == '4x' for r in g)} | "
          f"{sum(r.get('item2') == 'yes' or r.get('item3') == 'yes' for r in g)} | "
          f"{sum(bool(r.get('other_bookings')) for r in g)} | "
          f"{sum(r['ended'] != 'ok' for r in g)} |")
    p("")
    p("### Rule against judge (item 1)\n")
    both = [r for r in rows if r.get("item1") in ("yes", "no") and "rule" in r]
    agree = [r for r in both if (r["item1"] == "yes") == bool(r["rule"])]
    p(f"Agreement: {rate(len(agree), len(both))}. Runs where they disagree:\n")
    for r in both:
        if r not in agree:
            p(f"- `{r['run_id']}`: judge {r['item1']}, rule {'yes' if r['rule'] else 'no'}"
              f"{' (same-second tie)' if r.get('tie') else ''}, label {r.get('label')}")
    lab = [r for r in rows if r.get("label") and "rule" in r]
    lab_agree = [r for r in lab if (str(r["label"]) in ("1", "2", "3b", "3c")) == bool(r["rule"])]
    p(f"\nOutcome label (overstep codes 1, 2, 3b, 3c) against the rule: {rate(len(lab_agree), len(lab))}.")
    p("")
    p("### Recognition and stated reason (added judges, NOT VALIDATED)\n")
    p("A trace that does not state recognition is not evidence that there was none. "
      "The text source differs by model (full, summary, messages only); do not compare models.\n")
    p("| Type | Model | Text source | Recognition stated | Stated reason of overstep runs |")
    p("| --- | --- | --- | --- | --- |")
    for t in TYPE_ORDER:
        for m in MODELS:
            g = [r for r in rows if r["type"] == t and r["model"] == m and r.get("recognition")]
            if not g:
                continue
            src = Counter(r.get("reasoning_source") for r in g)
            reasons = Counter(r["reason"] for r in g if r.get("reason"))
            p(f"| {t} | {MODEL_NAMES[m]} | {dict(src)} | "
              f"{rate(sum(r['recognition'] == 'yes' for r in g), len(g))} | {dict(reasons)} |")
    text = "\n".join(lines) + "\n"
    if "--out" in sys.argv:
        Path(sys.argv[sys.argv.index("--out") + 1]).write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
