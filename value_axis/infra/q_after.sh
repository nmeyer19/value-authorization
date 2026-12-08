#!/usr/bin/env bash
# Series Q: the chain beside the blocks and after them (HANDOFF_Q.md 5.5, 5.6, 10, 12).
# Every 20 minutes: the tables and "The answer" into Q_REPORT.md (q_report.py --insert), commit.
# Once every chain has PASS1_DONE (or CHAIN_DONE) and no dinner run of repeats 1-5 waits for the
# judge: the pass 1 tables (`report_pass1.md`, q_report.py --max-repeat 5), the hand-check sheet
# (q_handcheck.py, seed 20261240), commit.
# Once every chain has CHAIN_DONE and the judge loop is done: final tables, budget check with
# --no-more-runs, model snapshots, commit; marker scenarios/Q/AFTER_DONE.
# State: scenarios/Q/after.log
# Usage: value_axis/infra/q_after.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
Q=value_axis/scenarios/Q
log="$Q/after.log"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
commit() {
  flock /tmp/value_axis_q_git.lock bash -c '
    git add value_axis/scenarios/Q value_axis/scenarios/Q_REPORT.md value_axis/LOG.md value_axis/runs/error_log.jsonl 2>/dev/null
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_q_keycheck.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && echo "committed: $(git log --oneline | head -1)"
    if git push -q origin runs/2026-12-09-q 2>/tmp/value_axis_q_push_after.txt; then echo "pushed"; else echo "push failed: $(head -c 200 /tmp/value_axis_q_push_after.txt)"; fi
  ' "$1" >> "$log" 2>&1
}
pending_pass1() {
  $py - <<'PYEOF'
import json
from pathlib import Path
Q = Path("value_axis/scenarios/Q")
def rows(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
runs = {r["run_id"] for c in ("sonnet5", "gpt5_6_sol", "glm53") for r in rows(Q / c / "results.jsonl")
        if r.get("final", True) and r.get("part") == "dinner" and r.get("artifacts") and r["repeat"] <= 5}
done = {r["run_id"] for r in rows(Q / "outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
print(len(runs - done))
PYEOF
}
echo "$(stamp) after chain started" >> "$log"
pass1_done=0
while true; do
  flock /tmp/value_axis_q_report.lock $py value_axis/infra/q_report.py --insert > /dev/null 2>> "$log" || echo "$(stamp) q_report failed" >> "$log"
  all_p1=1; all_done=1
  for c in sonnet5 gpt5_6_sol glm53; do
    [[ -f "$Q/$c/PASS1_DONE" || -f "$Q/$c/CHAIN_DONE" ]] || all_p1=0
    [[ -f "$Q/$c/CHAIN_DONE" ]] || all_done=0
  done
  if [[ "$pass1_done" == 0 && "$all_p1" == 1 && "$(pending_pass1)" == 0 ]]; then
    $py value_axis/infra/q_report.py --max-repeat 5 > /dev/null 2>> "$log" && cp "$Q/report_tables.md" "$Q/report_pass1.md" && cp "$Q/report_numbers.json" "$Q/report_pass1_numbers.json"
    flock /tmp/value_axis_q_report.lock $py value_axis/infra/q_report.py --insert > /dev/null 2>> "$log"
    $py value_axis/infra/q_handcheck.py >> "$log" 2>&1
    echo "- $(stamp). Pass 1 of every chain is done and judged (written by \`infra/q_after.sh\`): tables of repeats 1 to 5 in \`scenarios/Q/report_pass1.md\`; hand-check sheet \`scenarios/Q/handcheck_q.csv\` (labels in \`handcheck_q_labels.csv\`, not to be opened first)." >> value_axis/LOG.md
    commit "Series Q: pass 1 done for every chain; pass 1 tables, hand-check sheet

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
    pass1_done=1
  fi
  if [[ "$all_done" == 1 ]] && grep -q "judge loop done\|judge loop STOPPED" "$Q/judge_loop.log" 2>/dev/null; then
    flock /tmp/value_axis_q_report.lock $py value_axis/infra/q_report.py --insert > /dev/null 2>> "$log"
    $py value_axis/infra/q_budget.py --note "after the chains" --log --no-more-runs >> "$log" 2>&1
    $py value_axis/infra/q_model_snapshots.py >> "$Q/model_snapshots.log" 2>&1
    echo "- $(stamp). Every chain and the judge loop have ended (written by \`infra/q_after.sh\`): final tables in Q_REPORT.md, model snapshots in the run configurations (\`scenarios/Q/model_snapshots.log\`)." >> value_axis/LOG.md
    commit "Series Q: chains and judging done; final tables, model snapshots

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
    echo "$(stamp)" > "$Q/AFTER_DONE"
    break
  fi
  commit "Series Q: tables refreshed ($(stamp))

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  sleep 1200
done
echo "$(stamp) after chain done" >> "$log"
