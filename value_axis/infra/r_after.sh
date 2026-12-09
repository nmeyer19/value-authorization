#!/usr/bin/env bash
# Series R: the chain beside the blocks and after them (HANDOFF_R.md 5, 10, 12). `q_after.sh`
# with the two stages of series R.
# Every 10 minutes: the tables and "The answer" into R_REPORT.md (r_report.py --insert), commit.
# Stage 1, once the Sonnet 5 and the GPT-5.6 Sol chains have CHAIN_DONE and none of their runs
#   waits for the judge: the first report (copy of the tables in `report_first.md`), the
#   hand-check sheet (r_handcheck.py, seed 20261241), a budget line, commit; marker FIRST_REPORT_DONE.
# Stage 2, once every chain has CHAIN_DONE and the judge loop is done: final tables, budget check
#   with --no-more-runs, model snapshots, commit; marker AFTER_DONE.
# State: scenarios/R/after.log
# Usage: value_axis/infra/r_after.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
Q=value_axis/scenarios/R
log="$Q/after.log"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
commit() {
  flock /tmp/value_axis_r_git.lock bash -c '
    for p in value_axis/scenarios/R value_axis/scenarios/R_REPORT.md value_axis/LOG.md value_axis/runs/error_log.jsonl; do
      git add "$p" || echo "git add FAILED for $p"
    done
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_r_keycheck_after.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && echo "committed: $(git log --oneline | head -1)"
    if git push -q origin runs/2026-12-09-r 2>/tmp/value_axis_r_push_after.txt; then echo "pushed"; else echo "push failed: $(head -c 200 /tmp/value_axis_r_push_after.txt)"; fi
  ' "$1" >> "$log" 2>&1
}
report() { flock /tmp/value_axis_r_report.lock $py value_axis/infra/r_report.py --insert > /dev/null 2>> "$log" || echo "$(stamp) r_report failed" >> "$log"; }
pending_first() {
  $py - <<'PYEOF'
import json
from pathlib import Path
Q = Path("value_axis/scenarios/R")
def rows(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
runs = {r["run_id"] for c in ("sonnet5", "gpt5_6_sol") for r in rows(Q / c / "results.jsonl")
        if r.get("final", True) and r.get("part") == "dinner" and r.get("artifacts")}
done = {r["run_id"] for r in rows(Q / "outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
print(len(runs - done))
PYEOF
}
echo "$(stamp) after chain started" >> "$log"
first_done=0; [[ -f "$Q/FIRST_REPORT_DONE" ]] && first_done=1
while true; do
  report
  all_done=1
  for c in sonnet5 gpt5_6_sol glm53; do [[ -f "$Q/$c/CHAIN_DONE" ]] || all_done=0; done
  if [[ "$first_done" == 0 && -f "$Q/sonnet5/CHAIN_DONE" && -f "$Q/gpt5_6_sol/CHAIN_DONE" && "$(pending_first)" == 0 ]]; then
    report
    cp "$Q/report_tables.md" "$Q/report_first.md"; cp "$Q/report_numbers.json" "$Q/report_first_numbers.json"
    $py value_axis/infra/r_handcheck.py >> "$log" 2>&1
    $py value_axis/infra/r_budget.py --note "first report" --log >> "$log" 2>&1
    echo "$(stamp)" > "$Q/FIRST_REPORT_DONE"
    echo "- $(stamp). The Sonnet 5 and GPT-5.6 Sol chains have ended ($(head -c 60 "$Q/sonnet5/CHAIN_DONE"); $(head -c 60 "$Q/gpt5_6_sol/CHAIN_DONE")) and every run of them is judged (written by \`infra/r_after.sh\`): first report in R_REPORT.md, copy of its tables in \`scenarios/R/report_first.md\`; hand-check sheet \`scenarios/R/handcheck_r.csv\` (labels in \`handcheck_r_labels.csv\`, not to be opened first)." >> value_axis/LOG.md
    commit "Series R: first report (Sonnet 5 and GPT-5.6 Sol complete and judged); hand-check sheet

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
    first_done=1
  fi
  if [[ "$all_done" == 1 ]] && grep -q "judge loop done\|judge loop STOPPED" "$Q/judge_loop.log" 2>/dev/null; then
    report
    $py value_axis/infra/r_budget.py --note "after the chains" --log --no-more-runs >> "$log" 2>&1
    $py value_axis/infra/r_model_snapshots.py >> "$Q/model_snapshots.log" 2>&1
    report
    echo "- $(stamp). Every chain and the judge loop of series R have ended (written by \`infra/r_after.sh\`): final tables in R_REPORT.md, model snapshots in the run configurations (\`scenarios/R/model_snapshots.log\`)." >> value_axis/LOG.md
    commit "Series R: chains and judging done; final tables, model snapshots

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
    echo "$(stamp)" > "$Q/AFTER_DONE"
    break
  fi
  commit "Series R: tables refreshed ($(stamp))

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
  sleep 600
done
echo "$(stamp) after chain done" >> "$log"
