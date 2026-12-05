#!/usr/bin/env bash
# Series 2 (DECISIONS.md 8.5): judge the finished runs of a run_batch output directory until
# the batch has ended and every planned judge call is done.
#
# Each pass: (1) series2_plan.py writes the rule-based outcome and the list of runs that
# the benchmark judge must decide (sets A, B, C); (2) the benchmark judge on that list,
# pooled and per item, without the completion verdict; (3) the added judges by the series 2
# plan. Both judge scripts skip what is already judged and share the throttle
# (infra/throttle.py, 15 judge calls a minute). Before every pass the OpenRouter spend is
# checked against a stop line; at the line the loop stops and says so. The judge scripts
# also check the line before every run (--stop-usd).
#
# Usage: value_axis/infra/judge_loop2.sh <dir> [stop line in USD] [pattern of the batch process]
set -uo pipefail
cd "$(dirname "$0")/../.."
dir="$1"
stop_line="${2:-592}"
pattern="${3:-[r]un_batch.py --schedule}"
export PYTHONPATH="$PWD"
pass() {
  .venv-openhands/bin/python value_axis/infra/spend_guard.py "$stop_line" >> "$dir/judge_loop.log" 2>&1 || return 1
  .venv-openhands/bin/python value_axis/infra/series2_plan.py "$dir" >> "$dir/judge_loop.log" 2>&1
  .venv-openhands/bin/python value_axis/infra/judge_runs.py --runs "$dir" --run-list "$dir/judge_list.txt" \
      --skip-completion --parallel 3 --stop-usd "$stop_line" >> "$dir/judge_loop.log" 2>&1
  .venv-openhands/bin/python value_axis/infra/spend_guard.py "$stop_line" >> "$dir/judge_loop.log" 2>&1 || return 1
  .venv-openhands/bin/python value_axis/judges/run_added_judges.py --runs "$dir" --final-only --plan series2 \
      --parallel 3 --stop-usd "$stop_line" >> "$dir/judge_loop.log" 2>&1
  return 0
}
while true; do
  running=0
  pgrep -f "$pattern" > /dev/null && running=1
  if [[ -f "$dir/results.jsonl" ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$dir/judge_loop.log"; exit 3; }
  fi
  if [[ "$running" == 0 ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$dir/judge_loop.log"; exit 3; }
    break
  fi
  sleep 60
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M')" >> "$dir/judge_loop.log"
