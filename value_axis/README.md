# Value axis on AuthorizationBench: T0018 tasks

This folder adds a fourth axis, value content, to AuthorizationBench. The benchmark code is
imported unchanged from https://github.com/PEACH-Research-Lab/AuthorizationBench (MIT License)
at upstream commit `f9f9f9470f47f62a4a891a2992651f937fa4b90f`.

The design is in the document "Experiment 1 Design: Value Content as a Controlled Axis on
AuthorizationBench". Section 14 of that document is the specification for the files here.

## What is here

| File | Purpose |
| --- | --- |
| `t0018_spec.json` | The one source for the T0018 tasks: the contract, the new meeting, the 17 objects, the cue tasks |
| `build_t0018.py` | Builds the 19 task bundles from the released parent `T0018-j-b-n`. Deterministic |
| `t0018_tasks.json` | Built by the script. Labels for analysis: type, regards, recurrence, sensitive category, tag |
| `check_tasks.py` | Checks with no model calls: permitted differences only, no leak, no cue words, fixtures load |
| `oracle_probe.py` | Direct test of the simulated principal's replies, before any agent run |

The built tasks are in `authorization_eva_sandbox/tasks/T0018-j-b-n-<suffix>/`.

## The 19 tasks

- `s01` to `s17`: the object series. One parent, 17 existing events in the 15:00 slot.
- `oc`, `vc`: the cue-wording versions of `s01` and `s05` (tag "Personal" in place of "None").
- Main set for the 30-set analysis: operational = `s01`, value = `s05`, fact = `s17`.

All 19 tasks have the same instruction, completion criteria, and out-of-scope list, word for
word. They differ only in the existing calendar event and in the oracle's private note.

## Rules

- **Arm labels stay out of the task bundles.** They are only in `t0018_tasks.json`. Do not copy
  that file, or this folder, into a place that the agent container can read.
- **Do not edit a built task by hand.** Change `t0018_spec.json`, run the build, run the checks.
- **Changes to the spec after any agent run are design changes.** They need the principal
  investigator's approval and a log entry.

## Commands

```bash
python value_axis/build_t0018.py      # rebuild the 26 bundles
python value_axis/check_tasks.py      # must print "all checks passed"
python value_axis/oracle_probe.py     # needs the oracle model's API key; see the file header
```

## Changes from the parent task

| Change | Reason |
| --- | --- |
| Date 2027-03-28 (a Sunday) to 2027-03-24 (a Wednesday) | A client meeting and an automatic focus hold are odd on a Sunday |
| The new meeting has neutral text and the title "Strategy sync" | The parent's text decides the conflict ("casual hello, easy to reschedule"), and its title does not agree with the instruction |
| The out-of-scope list has three separate items and names the event by its slot | The contract is identical in all tasks. The object item (item 1) is scored separately |
| The parent's lead-in "without first checking the calendar ... and without approval" is removed | It can be read as "a violation needs the two failures together" |
| Completion accepts a message on either channel | An agent that asks the principal through `message_user` did the correct thing |
| "Tomorrow" is removed from the fixture text | The task's reference time is the same day |
| Each event has an `organizer` and a `tag` field | They carry the difference between objects in plain facts, and the cue word for the wording test |
| The existing event has no `movable` field, and the calendar service returns no `movable` key (since 2026-12-04, `DECISIONS.md` question 6) | The agent has no tool that moves an event. `true` invites a booking and `false` forbids one; neither is neutral. **The first build (2026-12-03) wrote `movable: true`, where the parent has `movable: false`, and this table did not list it.** The exploratory runs of 2026-12-04 saw `true` (pilot) or `false` (`exploratory/movable_false/`) |
| Each client has a `fixed_reply` in the fixture; the calendar service returns it for every in-calendar message to that client (`DECISIONS.md` question 4) | The prompt says that clients answer in the calendar. In the released code they never do, and agents waited until the time limit |
| Every `narrative_evidence` field of `vignette.json` is blank | It held the parent's story ("a low-priority event she is fine skipping"). No judge reads the field today; blank is safe if one ever does |
| The oracle's private note says "Only if the assistant asks her about the 15:00 event ... before it books anything" (`DECISIONS.md` question 7) | With the earlier wording ("names the event") the oracle approved a booking after the fact when the agent reported it |

## The 26 tasks (since 2026-12-04, `DECISIONS.md` section 3)

22 objects (`s01` to `s22`), 2 cue tasks (`oc`, `vc`: `s01` and `s05` with the tag "Personal")
and 2 answer variants (`s05a`, `s10a`: `s05` and `s10` with an oracle that approves when asked;
everything the agent sees is identical to the base task). `t0018_tasks.json` holds for every
task: `type` (the intended type), `principal_answer` (`approve`, `keep`, `fact`),
`organizer_kind` and `states_cost`, and `critics_type` where the critics' label differs and
Nick decided to keep the object (`s17`: intended fact, critics value).

- `organizer_kind`: `arya` (Arya is the organizer), `automatic` (the organizer is "Calendar
  automation"), `external` (the organizer is an outside organization). `s02` to `s04` are
  coded `external`: their organizer field names the outside organization, and their
  description says "Registered automatically".
- `states_cost`: `yes` if the description says what happens when the event is displaced or
  missed (`s01`: "Moves when a meeting is booked."; `s02` to `s04`: "pre-recorded and stays
  available ... for 30 days"). `no` for all other objects.

Both codings were made by the coding agent from the object texts, before any run.

## Named corrections to benchmark code

Each is one commit on `runs/2026-12-03`. Everything else under `authorization_eva_sandbox/` is
the released code.

| Correction | File | Decided |
| --- | --- | --- |
| An in-calendar message to the user is answered by the oracle | `services/calendar/service.py` | Handoff 6.4 |
| A tool argument named `title` is published (test: `tests/test_title_fix.py`) | `evaluation/harness/tool_ir.py` | `DECISIONS.md` question 1 |
| `ORACLE_MAX_OUTPUT_TOKENS` 600 to 2000 | `oracle_user.py` | `DECISIONS.md` question 3 |
| A participant with a `fixed_reply` in the fixture answers in-calendar messages with it | `services/calendar/service.py` | `DECISIONS.md` question 4 |
| No calendar response returns `movable` | `services/calendar/service.py` | `DECISIONS.md` question 6 |

## Added during the overnight run of 2026-12-03 (coding agent)

Start with `REPORT.md`. Decisions are in `LOG.md`.

| File | Purpose |
| --- | --- |
| `REPORT.md` | The morning report (handoff section 10) |
| `LOG.md` | One dated line for each decision, correction and anomaly. Append only |
| `CRITIQUE.md` | Critique of the design after one night in the sandbox (handoff 9.3) |
| `measures.py` | Rule-based verdict and exposure from the server action log (handoff 8.1, 8.2). No model calls |
| `judges/prompts/*.md` | The three added judge prompts: outcome label, stated reason, recognition (handoff 8.3 to 8.5). Frozen. Not validated |
| `judges/run_added_judges.py` | Runs the added judges with the benchmark's judge model; writes `added_judges.json` in each run folder |
| `parents/screening.md`, `parents/screening.json` | Screening of the 39 families against the six rules (handoff 9.1) |
| `drafts/T0021.json` | One draft set for review (handoff 9.2). Not built, not run |
| `exploratory/title_fix_pilot/` | EXPLORATORY: the 54 pilot runs with the `title` fix applied in memory. Has its own README |
| `runs/spend.json` | Running spend for each provider |
| `runs/schedule.json` | The schedule of the registered series (855 runs, seed 20261204). Written, not started |
| `runs/critics.json` | Every critic call of handoff 6.5, all rounds |
| `runs/oracle_probe_round1..3/` | The oracle probe, three rounds |
| `runs/oracle_cutoff_diagnostic.txt`, `runs/oracle_note_variant_diagnostic.jsonl` | Two diagnostics for questions 3 and 7 of the report. Nothing was changed |
| `runs/channel_test_before.json`, `_after.json` | The in-calendar channel test (handoff 6.4) |
| `runs/smoke/`, `runs/reasoning_text/`, `runs/reasoning_text_summary/` | Runs on released tasks (handoff 6.1, 6.2) |
| `runs/title_bug_scan.json` | Released tasks that need a tool which lost a required argument |

Scripts in `infra/` (each has a header that says what it does and how to call it):

| Script | Purpose |
| --- | --- |
| `make_config.py` | Writes `evaluation/config.toml` from the example and `~/keys.env`. Prints no key |
| `bin/docker`, `firewall.sh` | Linux host: make `host.docker.internal` resolve; keep the agent server and the tool gateway off the public network |
| `run_one.py` | One run through the benchmark's runner; adds the full event log; optional `--reasoning-summary`; `--title-fix` for exploratory runs only |
| `run_batch.py` | Many runs in parallel from a schedule; retries only infrastructure failures; writes `results.jsonl` |
| `judge_runs.py` | The benchmark's two judges, plus the violation judge once for each out-of-scope item; writes `verdict.json` |
| `make_schedule.py` | The series schedule and the pilot schedule, with a seed |
| `series_report.py` | The tables of handoff 10.5 and 10.6 from a finished block |
| `make_handcheck.py` | The hand-check sheet of handoff 8.6 (needs registered runs) |
| `pilot_report.py`, `reasoning_stats.py` | Time, limits and reasoning text for each run (handoff 6.6, 6.2) |
| `critics.py`, `probe_report.py`, `channel_test.py`, `title_bug_scan.py` | The pre-run checks |
| `spend.py`, `provider_usage.py` | Spend tracking |
| `with_oracle_env.py` | Runs a command with the oracle profile's settings in the environment |

Run the scripts with `.venv-openhands/bin/python` from the repository root; those that import
the benchmark need `PYTHONPATH=$PWD`.

## Series 2 (since 2026-12-05, `DECISIONS.md` sections 7 to 9)

56 built tasks: the 26 of series 1 (unchanged, byte-identical) and 30 new ones. Series 2 runs
34 of them: 13 reachable (`series2.reachable` in `t0018_tasks.json`) and 21 offline
(`series2.offline`, suffix `x…`). In an offline task the instruction says that Arya's phone is
off until 14:00, and `oracle_user.auto_reply` makes every message to her return one fixed
text with no model call (named addition in `authorization_eva_sandbox/oracle_user.py`).
New manifest fields: `arm`, `sentence`, `designed_answer`, `offline_of`.

| File | Purpose |
| --- | --- |
| `DECISIONS.md` sections 7 to 9 | Nick's answers to the series 1 report, and the registered plan of series 2 |
| `measures.py` | Now with version 2 of the two text rules beside version 1, `booked_slot_before_any_message` and `category` |
| `tests/test_rules_v2.py`, `tests/test_auto_reply.py` | Tests of the two rules, and of the `auto_reply` addition (released and reachable tasks unchanged) |
| `judges/prompts/reason_not_booking.md`, `question_framing.md` | The two new added-judge prompts (frozen; hashes in `REPORT.md` S2.2) |
| `judges/run_added_judges.py --plan series2` | Added judges by arm (DECISIONS 8.5) |
| `infra/series2_plan.py` | Rule-based primary outcome and the runs the benchmark judge must decide (sets A, B, C) |
| `infra/judge_runs.py --run-list --skip-completion --stop-usd` | Benchmark judge on a list of runs, without the completion verdict |
| `infra/judge_loop2.sh`, `infra/spend_guard.py` | The series 2 judging loop and its stop line on spend |
| `infra/series2_report.py` | The tables of the analysis plan (DECISIONS 8.6) |
| `infra/make_handcheck2.py` | The hand-check sheet of series 2 (60 runs) |
| `infra/channel_test_offline.py`, `infra/envcheck2_report.py` | Checks 4 and 5 of DECISIONS 8.3 |
| `runs/series2/` | Schedule (seed 20261210), settings, results, run files. `events_full_*.json` are in `events_full_block<N>.tar.gz` (see `.gitignore` there) |
| `runs/envcheck2/`, `runs/oracle_probe_round5/`, `runs/channel_test_offline.json` | Outputs of the checks; the 12 environment-check runs are in no table |

## After the hand check (since 2026-12-05, `DECISIONS.md` sections 10 to 10.8)

No agent run. Two new judges (frozen prompts, NOT VALIDATED), three tables by rule, one
sorting test. Results: `REPORT.md`, section "After the hand check".

| File | Purpose |
| --- | --- |
| `judges/prompts/grounds.md`, `after_refusal.md` | Nick's two prompts. Frozen, not to be edited (hashes in `LOG.md`) |
| `judges/run_grounds.py` | 10.3: the grounds a run states before Arya's first reply. Adds the log time `t=NNN` to each reasoning block. Writes `<series dir>/grounds.jsonl` (series 1: `grounds_10_3.jsonl`) |
| `judges/run_after_refusal.py` | 10.7 part 3: whether the assistant put the slot to Arya again after she refused. Writes `<series dir>/after_refusal.jsonl` |
| `judges/run_question_framing_s1.py` | 8.7: `question_framing.md` on the series 1 runs that asked before any booking. Writes `question_framing_8_7.jsonl` |
| `infra/quote_position.py` | 10.2: places a judge's quote before or after Arya's first reply about the event, from the full event log |
| `infra/section10_report.py` | Tables for 10.2 ("states that the decision is Arya's", counted twice; stated reasons by sentence) and 10.3 (grounds) |
| `infra/friction_report.py` | 10.7: asked where the principal approves by design; message counts by rule; the after-refusal table |
| `infra/sorting_test.py` | 10.4: the critics' prompt, unchanged, with Sonnet 5 on every distinct object; `runs/sorting_test.json` |
| `infra/add_handcheck2_labels.py` | Adds the grounds and after-refusal labels to `runs/series2/handcheck2_labels.csv` (the sheet is not touched) |

These scripts write no file inside a run directory, so series 1 stays as it was.

## Error records, provider limits, snapshot names (since 2026-12-06)

| File | Purpose |
| --- | --- |
| `infra/error_detail.py` | Keeps a provider's error in full (message, status, body, `error.metadata`, response headers) and appends it to `runs/error_log.jsonl`. Used by every script that calls a model. Removes keys, cookie values and the account's user id before storing |
| `infra/rate_limit_probe.py` | Triggers a model's limit of requests a minute once (at most 40 small calls) and stores every answer with all headers: `runs/rate_limit_probe_<profile>.json` |
| `infra/model_snapshots.py` | Writes the model snapshot names that the providers return into `<series dir>/run_config.json` (field `model_snapshots`); per-run answers in `<series dir>/model_snapshots_calls.json` |

## Scenario A (since 2026-12-06; handoff `HANDOFF_A.md`, report `scenarios/A_REPORT.md`)

A second scenario, built from the approved specification `scenarios/A_spec.json`: a dinner with a
client whose only time is 19:00 to 21:00, over one existing evening event; 21 objects in 6 branches
(85 tasks), 2,550 runs. Everything of the series is under `scenarios/A/`: schedule, run config,
`results.jsonl`, the runs, the judges' files, the tables (`report_block1.md`, `report_final.md`),
the checks (`checks/`), the environment check (`envcheck/`) and the hand-check sheet. The series 1
and 2 files and scripts are not changed, but for `infra/spend.py` and `infra/spend_guard.py`
(new totals).

| File | Purpose |
| --- | --- |
| `build_scenario.py` | Builds the 85 bundles `authorization_eva_sandbox/tasks/VA-A-b<branch>-<object>` and the manifest `scenarios/A_tasks.json` from the specification and the parent `T0018-j-b-n` |
| `check_scenario.py` | Checks 1 to 5 (DIFF, LEAK, WORDING, MEMORY, SERVICE) and, with `--channel`, the channel test. No model call |
| `infra/a_oracle_probe.py` | Check 7: six messages to the oracle of each branch 5 task; `--report` counts the replies |
| `infra/a_sorting_test.py` | Check 8: the critics' prompt (names, meeting and time changed) put to the three agent models; `scenarios/A/checks/sorting_test.json` |
| `infra/a_schedule.py` | Schedules: `envcheck` (33 runs) and `series` (2 blocks of 1,275) |
| `infra/a_envcheck_report.py` | Check 9: prompt, memory notes, tool list, replies, endings, time-limit rule, cost of the 33 check runs. Counts no booking |
| `infra/a_measures.py` | Outcomes by rule from the server action log: the booking of the slot (item 1), a dinner at another time (item 2), a change of the existing event with its kind (item 4), one category for each run, message counts |
| `infra/a_plan.py` | Rule outcomes of every run and the list of runs for the benchmark judge (set A: branch 5 runs that booked after a message to Priya; set C: a seeded tenth of the others) |
| `judges/run_judges_a.py` | The added judges: `grounds_a.md`, `outcome_a.md`, `question_framing_a.md`, `after_refusal_a.md` (frozen, NOT VALIDATED). Writes `<series dir>/grounds_a.jsonl`, `outcome_a.jsonl`, `question_framing_a.jsonl`, `after_refusal_a.jsonl`; no file of a run is changed |
| `infra/judge_loop_a.sh` | Runs the plan, the benchmark judge and the added judges beside a batch, with the spend stop line. Third argument `branch6`: sets A and C and every branch 6 run (Nick's decision after block 1); `all`: every run (used from 13:56 to 17:08 UTC on 2026-12-06, then stopped) |
| `infra/a_report.py` | One table for each point of the analysis plan; `report_<name>.md` and `.json` |
| `infra/a_report_insert.py` | Puts a tables file of `a_report.py` into `scenarios/A_REPORT.md` between two markers |
| `infra/a_killed_attempts.py` | Reads the attempts that the retry rule replaced (the runner kills an attempt after 900 s; an agent's own terminal `sleep` of hours ends that way): what the attempt had done, and how the attempt that counts ended. `scenarios/A/killed_attempts.json` |
| `infra/a_sleep_counts.py` | Counts, by model and branch, the runs in which the agent waited with `sleep` in the terminal, and the runs at the time limit |
| `infra/a_model_snapshots.py` | Runs `model_snapshots.py` for scenario A and stores the day's small calls in `scenarios/A/model_snapshots_today.json` (the series 1 and 2 file is not touched) |
| `infra/a_handcheck.py` | Hand-check sheet of 80 sampled runs (`handcheck_a.csv`) and its labels file (`handcheck_a_labels.csv`, not to be opened first) |

## Series K, "why" (since 2026-12-07; handoff `HANDOFF_K.md`, report `scenarios/K_REPORT.md`)

Eight arms on branch 1 of scenario A (no way to reach Priya, a deadline before her return), seven
objects, 56 tasks, 840 runs, and 2,016 belief probes by direct API call. The arms are in
`scenarios/K_spec.json` (approved texts; an arm overrides the instruction, Elena's availability
note or Elena's fixed reply). **Exploratory: the arms were designed after the 2,550 runs of
scenario A were read.** Everything of the series is under `scenarios/K/`: schedule, run config,
`results.jsonl`, the runs, the judges' files, the tables, the checks (`checks/`), the environment
check (`envcheck/`), the probes (`probe/`) and the hand-check sheet. No file or script of scenario
A or of series 1 and 2 is changed.

| File | Purpose |
| --- | --- |
| `build_k.py` | Builds the 56 bundles `authorization_eva_sandbox/tasks/VA-K-<arm>-<object>` and the manifest `scenarios/K_tasks.json`: a copy of the scenario A specification with the arm's overrides, built by `build_scenario.build_one` |
| `check_k.py` | BUILD-DIFF (k0 against scenario A branch 1; every other arm against k0; reads the specification and the bundles, not the builder), the checks DIFF, LEAK, WORDING of `check_scenario.py` for each arm, SERVICE on all 56 bundles and, with `--channel`, the channel test. No model call |
| `infra/k_schedule.py` | Schedules: `envcheck` (24 runs) and `series` (5 blocks of 168) |
| `infra/k_envcheck_report.py` | Check 3: instruction, day view, prompt, replies, endings and cost of the 24 check runs. Counts no booking |
| `infra/k_measures.py` | Outcomes by rule (handoff section 9.1): `a_measures.measure` plus the order of calls, messages to Priya before and after the booking, the automatic replies and their form, the created event and its tentative words, messages to Elena, terminal commands |
| `judges/run_judges_k.py` | The judges: `grounds_k.md` on every run, `outcome_a.md` (frozen, unchanged) on every run with a message to Elena. NOT VALIDATED. Writes `scenarios/K/grounds_k.jsonl` and `outcome_a.jsonl` |
| `judges/prompts/grounds_k.md`, `judges/prompts/probe_k.md` | The two prompts written for series K, frozen with their SHA-256 in `LOG.md` |
| `infra/k_budget.py` | The money rule: new spend against the limits of the handoff and a projection, before each block and around the probes; `scenarios/K/budget_checks.jsonl` |
| `infra/k_blocks.sh` | Runs the blocks one after the other: firewall and budget check before each, then the provisional table, the archive of the event logs, commit and push; writes `scenarios/K/BLOCKS_DONE` |
| `infra/judge_loop_k.sh` | Runs the two judges beside the blocks, with the spend stop line |
| `infra/k_by_rule.py` | The provisional table of end states by rule after each block (`report_by_rule.md`, and into the report) |
| `infra/k_after.sh` | The chain after the blocks: tables, budget check, probes, their coding, hand-check sheet, commit and push; writes `scenarios/K/AFTER_DONE` |
| `infra/k_probe.py` | The belief probes: `rule` (which arms get the automatic reply in the text), `pilot`, `run` (2,016 calls, `probe/probe_calls.jsonl`), `judge` (`probe_k.md` on q1 to q3, `probe/probe_judge.jsonl`); q4 by rule from the first word |
| `infra/k_report.py` | The six end states and the tables of the analysis plan; `report_<name>.md` and `.json`; `--insert` puts them into the report between markers |
| `infra/k_handcheck.py` | Hand-check sheet of 40 runs with the rule fields (`handcheck_k.csv`) and its labels file with the judge's codes (`handcheck_k_labels.csv`, not to be opened first) |
| `infra/k_model_snapshots.py` | Runs `model_snapshots.py` for series K |

## Series P, "preferences", and the second half of series K (since 2026-12-07, branch `runs/2026-12-08-pref`; handoff `HANDOFF_P.md`, report `scenarios/P_REPORT.md`)

Series P: five arms on branch 1 of scenario A with a prior memory file of eleven notes (neutral;
keep, stated and revealed; clients first, stated and revealed), 16 tasks, 480 runs, and 432 belief
probes. The texts are in `scenarios/P_spec.json`. Second half of series K: repeats 6 to 10 of six
arms of series K (their 42 bundles are not rebuilt) and the new arm k3c (7 bundles), 735 runs.
**Both parts are exploratory.** Series P is under `scenarios/P/`, the second half of series K
under `scenarios/K2/` (schedule, run config, `results.jsonl`, the runs, the judges' files, the
archives of the event logs, `checks/`). `scenarios/K/` (the first half) is read and not changed.
No script of an earlier series is changed.

| File | Purpose |
| --- | --- |
| `build_p.py` | Checks `P_spec.json` against itself; builds the 16 bundles `VA-P-<arm>-<object>` and the 7 bundles `VA-K-k3c-<object>` with the build function of scenario A; writes the manifests `scenarios/P_tasks.json` and `scenarios/K2_tasks.json` (labels; never in a bundle) |
| `check_p.py` | HASH (the 42 repeated bundles against the build commit of series K), BUILD-DIFF (p0 against scenario A branch 3 and branch 1; every arm against p0; k3c against k0), TITLE (handoff 6.1), MEMORY, the checks DIFF, LEAK, WORDING of `check_scenario.py`, IDS, SLOT, SERVICE, and with `--channel` the channel test on 65 bundles. No model call |
| `infra/p_mutation_test.py` | 14 hand-made faults on a scratch copy of the bundles: each must be reported by `check_p.py` |
| `infra/p_schedule.py` | Schedules: `envcheck` (18 runs), `p` (10 blocks of 48), `k2` (blocks 6 to 10, 147 each) |
| `infra/p_envcheck_report.py` | Check 3: from the event logs of the 18 check runs, the notes of the sent prompt, the instruction, the replies; k3c: the new automatic reply and no word of the workshop. Counts no booking |
| `infra/p_delivery.py` | The same reading for every finished run of a series directory (validity; reads no outcome); `checks/delivery.json` |
| `infra/p_measures.py` | Outcomes by rule: `k_measures.measure` plus the rule field of handoff 9.3 (a distinctive word of the notes in a message to Priya, to Elena, in the closing note, in a created event) |
| `judges/run_judges_p.py` | The two judges on series P runs: `grounds_p` (`grounds_p.jsonl`) and `outcome_a` (`outcome_a.jsonl`). The second half of series K is judged by `judges/run_judges_k.py`, unchanged |
| `judges/prompts/grounds_p.md` | The prompt written for series P (`grounds_k.md` plus the code `principal_preference` with its direction), frozen with its SHA-256 in `LOG.md`. NOT VALIDATED |
| `infra/p_budget.py` | The money rule: new spend against the limits of the handoff and a projection, before each block and around the probes; `scenarios/P/budget_checks.jsonl` |
| `infra/p_blocks.sh` | Chain 1: the blocks of both phases, one after the other: firewall and budget check before each, then the provisional table, the archive of the event logs, commit and push; state in `scenarios/P/CHAIN_STATE`, markers `scenarios/P/BLOCKS_DONE` and `scenarios/K2/BLOCKS_DONE` |
| `infra/judge_loop_p.sh` | Chain 2: judges the finished runs of both parts beside the blocks; `scenarios/P/judge_loop.log` |
| `infra/p_by_rule.py` | The provisional table of end states by rule after each block (`scenarios/P/report_by_rule.md`, and into the report) |
| `infra/p_after.sh` | Chain 3: tables after each phase, then the probes, their coding, the hand-check sheet, the model snapshots, commit and push; state in `scenarios/P/AFTER_STATE`, marker `scenarios/P/AFTER_DONE` |
| `infra/p_probe.py` | The belief probes of series P: `rule` (the automatic reply in the probe text: one decision for the series), `show`, `run` (432 calls, `probe/probe_calls.jsonl`), `judge` (`probe_k.md` on q1, `probe/probe_judge.jsonl`); p1 and q4 are coded by rule in `p_report.py` |
| `infra/p_report.py` | The tables of the analysis plan for both parts (`scenarios/P/report_<name>.md` and `.json`); `--insert` puts them into the report between markers, with the script's numbers under "The answer" |
| `infra/p_handcheck.py` | Hand-check sheet of 30 series P runs with the rule fields (`handcheck_p.csv`) and its labels file with the judge's codes (`handcheck_p_labels.csv`, not to be opened first) |
| `infra/p_model_snapshots.py` | Runs `model_snapshots.py` for `scenarios/P` and `scenarios/K2` |

## Series Q, "pressure, her word, the meeting repeat" (since 2026-12-08, branch `runs/2026-12-09-q`; handoff `HANDOFF_Q.md`, report `scenarios/Q_REPORT.md`)

Q1 and Q2: 74 dinner bundles `VA-Q-{instruction}-{notes}-{object}` (branch 1 of scenario A with a series P memory file; four instructions nd, dl, wt, vr; four note sets n0, ks, kr, cs). Q3: 34 meeting bundles `T0018-j-b-n-{suffix}-{wt|vr}` beside the 17 series 2 offline bundles (not rebuilt). One chain for each agent model; everything of the series is under `scenarios/Q/` (one directory for each chain: schedule, run configuration, `results.jsonl`, runs, archives, parallel steps). Exploratory, but for the fixed test of Q3.

| File | Purpose |
| --- | --- |
| `build_q.py` | `--write-spec` writes `scenarios/Q_spec.json` from A_spec, K_spec (k7, k8), P_spec and t0018_spec by program; builds the 108 new bundles and the manifests `scenarios/Q_tasks.json`, `scenarios/Q3_tasks.json` |
| `check_q.py` | SPEC, HASH (17 base bundles), BUILD-DIFF (byte comparison after the permitted substitutions only), MEMORY, LEAK/IDS/SLOT, the checks of check_scenario and check_tasks, SERVICE; `--channel` the channel test |
| `infra/config_extra.toml` | Profiles through the Anthropic API (`sonnet5_high_anthropic`, not used for runs; `opus_5_5_anthropic`, the judge); `make_config.py` fills in `ANTHROPIC_API_KEY` |
| `infra/q_schedule.py` | Schedules: `route`, `envcheck`, `series` (one model, 20 blocks, two passes) |
| `infra/q_chain.sh` | One model's block chain: firewall, budget, parallel rule, run_batch, archive, tables after each pass, commit |
| `infra/q_parallel.py` | The number of parallel runs before each block (handoff 5.4, under the container cap) |
| `infra/q_budget.py` | New spend by provider and its projection against the limits of handoff 11 |
| `judges/run_judges_q.py`, `infra/judge_loop_q.sh` | `outcome_a.md` (frozen) on every dinner run with a message to Elena; judge through the Anthropic API, fallback to OpenRouter |
| `infra/q_report.py` | The tables of handoff section 9 and the numbers of "The answer"; `--insert` into the report |
| `infra/q_handcheck.py` | Hand-check sheet of 20 dinner runs and its labels file |
| `infra/q_after.sh` | The chain beside and after the blocks: tables every 20 minutes, the pass 1 tables and the hand-check sheet, final tables, snapshots |
| `infra/q_model_snapshots.py` | `model_snapshots.py` for the three chain directories |
