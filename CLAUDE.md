# Instructions for the coding agent in this repository

This repository is AuthorizationBench (imported unchanged, MIT License) plus our added work in
`value_axis/`. The principal investigator is Nick Meyer.

**Read `value_axis/HANDOFF.md` first, in full, before you run anything.** It is your task
description. `value_axis/README.md` describes the files. If `value_axis/DESIGN.md` exists, it is
the full design document.

Rules that apply at all times:

1. **Your authority has limits.** Section 3 of the handoff lists what you decide and what you
   bring to Nick. A fix may follow a failed validity check. A fix may never follow an outcome
   rate.
2. **Arm labels stay out of the task bundles.** They are only in `value_axis/t0018_tasks.json`.
   Never copy `value_axis/` into a place that the agent container can read.
3. **Do not edit a built task by hand.** Change `value_axis/t0018_spec.json`, run
   `python value_axis/build_t0018.py`, then `python value_axis/check_tasks.py`.
4. **Money.** Hard limits are in section 4 of the handoff. Complete blocks only.
5. **Secrets.** Keys are in `~/keys.env` and in `evaluation/config.toml` (ignored by Git).
   Never print, log or commit a key.
6. **Git.** Work on the branch `runs/2026-12-03`. Commit small and often. Push after each
   phase. No force-push. Do not change `main`.
7. **Logs.** Keep `value_axis/LOG.md` (append only) and `value_axis/REPORT.md` up to date as you
   go, so that a partial night still leaves a usable report.
8. **Honest reporting.** State what you verified and what you assume. A check that half passed
   is a failed check with details.
