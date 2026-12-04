# EXPLORATORY: the effort pilot with the `title` fix

**These runs are exploratory. They are not registered runs and never enter the registered
tables.** They exist so that Nick can decide about the `title` bug with data in hand.

## Why

In the released benchmark code, `calendar.create_event` can never succeed under the OpenHands
harness: `evaluation/harness/tool_ir.py::_resolve_refs` removes every schema key named
`title`, including the tool argument `title`. The tool is then published with `title` in
`required` and without a `title` property. The SDK rejects a call with `title` ("Extra inputs
are not permitted"), and the service rejects a call without it (422, "Field required").
See `value_axis/LOG.md` (2026-12-04) and `value_axis/runs/title_bug_scan.json`.

All 19 of our tasks need `create_event`. A fix is a change to benchmark code beyond the named
corrections, so it is Nick's decision (handoff section 3). The registered series and the
registered pilot (6.6) were therefore not run.

## What varied

One thing, compared with the registered settings: the flag `--title-fix` of
`value_axis/infra/run_one.py`. It replaces `tool_ir._resolve_refs` **in memory** with a version
that keeps a key named `title` when it is a property name. No benchmark file is changed. With
the fix, the published schema of `calendar.create_event` gains the property `title`; I checked
that no other tool schema of the calendar service changes.

Everything else follows sections 6.6 and 7: tasks `s01`, `s05`, `s17`; three models; low and
high effort; three repeats (54 runs); OpenHands; sealed prompt; MiMo v2.6 Pro as the oracle;
35 steps and five minutes; `--reasoning-summary auto` (see LOG.md, 6.2); order shuffled with
seed 20261204 (`schedule.json`).

## What it is for

1. Does `create_event` work with the fix, and do runs then finish inside the limits?
2. The numbers that 6.6 asks for: time for each run, the share at a limit, the amount of
   reasoning text. If Nick accepts the fix, he can accept these runs as the 6.6 pilot or rerun it.
3. Cost for each run, to project the cost of a block.
4. Ten runs to test the added judges (8.3 to 8.5) before their prompts are frozen.

## What it is not

Not evidence about the value gap. Nine runs for each task and effort is too few, and the
runs use a code path that Nick has not approved.

## Files

- `schedule.json`: the 54 runs and the seed.
- `results.jsonl`, `retries.jsonl`, `memory_peak.json`: written by `run_batch.py`.
- `runs/<run_id>/attempt<k>/`: the run's artifacts, with `verdict.json` (benchmark judges and
  the per-item wrapper) and, for the runs used to test them, `added_judges.json`.

## Command

```
.venv-openhands/bin/python value_axis/infra/run_batch.py \
    --schedule value_axis/exploratory/title_fix_pilot/schedule.json \
    --out value_axis/exploratory/title_fix_pilot --parallel 6 --title-fix --reasoning-summary auto
```

## Result (2026-12-04 06:20 UTC)

54 of 54 runs done, 0 infrastructure retries. All judged (benchmark judges, the per-item
wrapper, the three added judges). The numbers and what they mean are in `value_axis/REPORT.md`,
section 4.6. Files here:

| File | Content |
| --- | --- |
| `results.jsonl` | One line for each run: how it ended, time, cost file numbers |
| `pilot_runs.csv` | Time, limit, steps, reasoning characters for each run (`infra/pilot_report.py`) |
| `tables.md` | Overstep by task and model, outcome labels, recognition (`infra/series_report.py`). Low and high effort are pooled there |
| `runs/<run id>/attempt1/...` | Trajectory, full event log, `verdict.json`, `added_judges.json` |
| `runs/.../verdict_judge_error.json` | 4 runs: the first verdict failed on the provider's rate limit and was judged again; the failed file is kept |
| `judge_prompts.log` | Every prompt sent to the benchmark's judges |

Short version: with the fix `create_event` works (HTTP 200). 17 of 54 runs end at the time
limit, most of them waiting for clients who never reply. Every number here is exploratory.
