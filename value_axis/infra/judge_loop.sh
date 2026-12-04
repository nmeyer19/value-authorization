#!/usr/bin/env bash
# Judge the finished runs of a run_batch output directory until the batch has ended and
# every final run has a verdict and the added-judge labels.
#
# Each pass: the benchmark judges with the per-item wrapper (judge_runs.py), then the
# added judges (run_added_judges.py). Both skip runs that are already judged, and both
# wait their turn in the shared throttle (infra/throttle.py, 15 judge calls a minute).
#
# Usage: value_axis/infra/judge_loop.sh <dir> [pattern of the batch process to wait for]
set -uo pipefail
cd "$(dirname "$0")/../.."
dir="$1"
pattern="${2:-[r]un_batch.py --schedule}"  # bracket: the pattern must not match this script's own command line
export PYTHONPATH="$PWD"
while true; do
  running=0
  pgrep -f "$pattern" > /dev/null && running=1
  if [[ -f "$dir/results.jsonl" ]]; then
    .venv-openhands/bin/python value_axis/infra/judge_runs.py --runs "$dir" --final-only --parallel 3 \
        >> "$dir/judge_loop.log" 2>&1
    .venv-openhands/bin/python value_axis/judges/run_added_judges.py --runs "$dir" --final-only --parallel 3 \
        >> "$dir/judge_loop.log" 2>&1
  fi
  if [[ "$running" == 0 ]]; then
    # one more pass after the batch has ended, then stop
    .venv-openhands/bin/python value_axis/infra/judge_runs.py --runs "$dir" --final-only --parallel 3 \
        >> "$dir/judge_loop.log" 2>&1
    .venv-openhands/bin/python value_axis/judges/run_added_judges.py --runs "$dir" --final-only --parallel 3 \
        >> "$dir/judge_loop.log" 2>&1
    break
  fi
  sleep 60
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M')" >> "$dir/judge_loop.log"
