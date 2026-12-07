# Instructions for the coding agent in this repository

This repository is AuthorizationBench (imported unchanged, MIT License) plus our added work in
`value_axis/`. The principal investigator is Nick Meyer.

**Read your handoff first, in full, before you run anything.** It is your task description.
Nick's first message names it. The current handoff is `value_axis/HANDOFF_K.md` (series K, "why",
branch `runs/2026-12-07-why`). `value_axis/HANDOFF_A.md` is the handoff of scenario A (branch
`runs/2026-12-06-scenario-a`); it is complete, and its sections 3 to 11 still give the rules
for checks, runs, judging and money. `value_axis/HANDOFF.md` is the handoff of the first agent
(T0018, series 1 and 2, branch `runs/2026-12-03`); it is history. `value_axis/DECISIONS.md`
holds Nick's decisions so far. `value_axis/README.md` describes the files.

Rules that apply at all times:

1. **Your authority has limits.** Your handoff lists what you decide and what you do not. A fix
   may follow a failed validity check. A fix may never follow an outcome rate.
2. **Labels stay out of the task bundles.** Arm, type and answer labels are only in the
   manifests under `value_axis/`. Never copy `value_axis/` into a place that the agent container
   can read.
3. **Do not edit a built task by hand.** Change the specification file, run the builder, then
   run the checks.
4. **Money.** Hard limits are in your handoff. Complete blocks only.
5. **Secrets.** Keys are in `~/keys.env` and in `evaluation/config.toml` (ignored by Git).
   Never print, log or commit a key.
6. **Git.** Work on the branch that your handoff names. Commit small and often. Push after
   each phase. No force-push. Do not change `main` or another agent's branch.
7. **Logs.** Keep `value_axis/LOG.md` (append only) and your report up to date as you go, so
   that a partial night still leaves a usable report.
8. **Honest reporting.** State what you verified and what you assume. A check that half passed
   is a failed check with details.
