#!/usr/bin/env bash
# Scenario A (HANDOFF_A.md section 9): judge the finished runs of a run_batch output
# directory until the batch has ended and every planned judge call is done.
#
# Each pass: (1) a_plan.py writes the rule-based outcomes and the list of runs for the
# benchmark judge (sets A and C); (2) the benchmark judge on that list, pooled and per item,
# without the completion verdict; (3) the added judges: outcome_a, question_framing_a,
# after_refusal_a, grounds_a. Every judge script skips what is already judged and waits its
# turn in the shared throttle (infra/throttle.py, 15 judge calls a minute). Before every
# step the OpenRouter spend is checked against the stop line; at the line the loop stops
# and says so. The judge scripts also check the line before every run (--stop-usd).
#
# Usage: value_axis/infra/judge_loop_a.sh <dir> <stop line in USD> [pattern of the batch process]
set -uo pipefail
cd "$(dirname "$0")/../.."
dir="$1"
stop_line="$2"
pattern="${3:-[r]un_batch.py --schedule}"
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
log="$dir/judge_loop.log"
guard() { $py value_axis/infra/spend_guard.py "$stop_line" >> "$log" 2>&1; }
pass() {
  guard || return 1
  $py value_axis/infra/a_plan.py "$dir" >> "$log" 2>&1
  $py value_axis/infra/judge_runs.py --runs "$dir" --run-list "$dir/judge_list.txt" \
      --skip-completion --parallel 3 --stop-usd "$stop_line" >> "$log" 2>&1
  for judge in outcome framing after_refusal grounds; do
    guard || return 1
    $py value_axis/judges/run_judges_a.py "$judge" "$dir" --parallel 3 --stop-usd "$stop_line" \
        >> "$dir/judge_${judge}.log" 2>&1
  done
  return 0
}
while true; do
  running=0
  pgrep -f "$pattern" > /dev/null && running=1
  if [[ -f "$dir/results.jsonl" ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
  fi
  if [[ "$running" == 0 ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
    break
  fi
  sleep 60
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"
