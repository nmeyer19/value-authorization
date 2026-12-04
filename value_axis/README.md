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
python value_axis/build_t0018.py      # rebuild the 19 bundles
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
