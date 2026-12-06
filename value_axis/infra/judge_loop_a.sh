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
# Mode "all" (third argument): the benchmark judge on every run, as the handoff requires when
# rule and judge agree on item 1 in under 97% of set C (block 1: 108 of 113). The added judges
# come first in every pass; the benchmark judge takes sets A and C first and at most 150 runs
# in one pass.
#
# Mode "branch6" (Nick's decision of 2026-12-06, 17:0x UTC, which stopped mode "all"): the
# benchmark judge reads set A, set C and every run of branch 6, and no other run.
#
# Usage: value_axis/infra/judge_loop_a.sh <dir> <stop line in USD> [sample|branch6|all] [pattern of the batch process]
set -uo pipefail
cd "$(dirname "$0")/../.."
dir="$1"
stop_line="$2"
mode="${3:-sample}"                       # "all": the benchmark judge on every run
pattern="${4:-^[^ ]*python value_axis/infra/run_batch.py}"
plan_option=""; [[ "$mode" == "all" ]] && plan_option="--all"
[[ "$mode" == "branch6" ]] && plan_option="--branch6"   # sets A and C and every branch 6 run
chunk=150
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
log="$dir/judge_loop.log"
guard() { $py value_axis/infra/spend_guard.py "$stop_line" >> "$log" 2>&1; }
pass() {
  for judge in outcome framing after_refusal grounds; do
    guard || return 1
    $py value_axis/judges/run_judges_a.py "$judge" "$dir" --parallel 3 --stop-usd "$stop_line" \
        >> "$dir/judge_${judge}.log" 2>&1
  done
  guard || return 1
  $py value_axis/infra/a_plan.py "$dir" $plan_option >> "$log" 2>&1
  # The runs of the plan that have no verdict yet: sets A and C first, then (mode "all") every
  # other run. At most $chunk runs in one pass, so that the added judges get their turn.
  $py - "$dir" "$chunk" >> "$log" 2>&1 <<'PYEOF'
import json, sys
from pathlib import Path
out, chunk = Path(sys.argv[1]), int(sys.argv[2])
rows = json.loads((out / "judge_plan.json").read_text())["runs"]
todo = [r for r in rows if r["sets"] and not (Path(r["artifacts"]) / "verdict.json").is_file()]
todo.sort(key=lambda r: {"A": 0, "C": 1}.get(r["sets"][0], 2))
(out / "judge_list_pass.txt").write_text("".join(r["artifacts"] + "\n" for r in todo[:chunk]))
print(f"benchmark judge: {len(todo)} runs without a verdict, {min(chunk, len(todo))} in this pass")
PYEOF
  if [[ -s "$dir/judge_list_pass.txt" ]]; then
    $py value_axis/infra/judge_runs.py --runs "$dir" --run-list "$dir/judge_list_pass.txt" \
        --skip-completion --parallel 3 --stop-usd "$stop_line" >> "$log" 2>&1
  fi
  return 0
}
left() {
  $py - "$dir" <<'PYEOF'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
rows = json.loads((out / "judge_plan.json").read_text())["runs"]
print(sum(1 for r in rows if r["sets"] and not (Path(r["artifacts"]) / "verdict.json").is_file()))
PYEOF
}
while true; do
  running=0
  pgrep -f "$pattern" > /dev/null && running=1
  if [[ -f "$dir/results.jsonl" ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
  fi
  if [[ "$running" == 0 ]]; then
    pass || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
    # after the batch: go on until no planned run is without a verdict (a pass that makes
    # no progress three times in a row ends the loop, so that an error cannot loop for ever)
    now_left=$(left)
    if [[ "$now_left" == 0 ]]; then break; fi
    if [[ "$now_left" == "${last_left:-}" ]]; then stalls=$(( ${stalls:-0} + 1 )); else stalls=0; fi
    last_left=$now_left
    if [[ "$stalls" -ge 3 ]]; then echo "judge loop: no progress, $now_left runs left" >> "$log"; break; fi
    continue
  fi
  sleep 60
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"
