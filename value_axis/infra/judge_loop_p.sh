#!/usr/bin/env bash
# Series P and the second half of series K (HANDOFF_P.md section 9): judge the finished runs
# beside the blocks, until both phases have ended (<dir>/BLOCKS_DONE exists in both
# directories) and every run is judged. The form of `infra/judge_loop_k.sh`.
# Each pass, for each of the two directories:
#   scenarios/P    `outcome_a.md` (frozen, unchanged) on every run with a message to Elena,
#                  then `grounds_p.md` on every run            (judges/run_judges_p.py)
#   scenarios/K2   `outcome_a.md`, then `grounds_k.md` (frozen, unchanged) on every run
#                                                              (judges/run_judges_k.py)
# Each judge script skips what is judged and waits its turn in the shared throttle (15 judge
# calls a minute). The OpenRouter spend is checked against the stop line before every pass
# and, inside the judge scripts, before every run.
# No process test: the end of the blocks is the marker file that p_blocks.sh writes.
# State: value_axis/scenarios/P/judge_loop.log; the last line begins "judge loop done" or
# "judge loop STOPPED".
#
# Usage: value_axis/infra/judge_loop_p.sh <stop line in USD>
set -uo pipefail
cd "$(dirname "$0")/../.."
stop_line="$1"
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
pdir=value_axis/scenarios/P
kdir=value_axis/scenarios/K2
log="$pdir/judge_loop.log"
guard() { $py value_axis/infra/spend_guard.py "$stop_line" >> "$log" 2>&1; }
left() {
  $py - "$pdir" grounds_p.jsonl "$kdir" grounds_k.jsonl <<'PYEOF'
import json, sys
from pathlib import Path
total = 0
for d, grounds in ((sys.argv[1], sys.argv[2]), (sys.argv[3], sys.argv[4])):
    out = Path(d)
    def rows(name):
        p = out / name
        return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
    runs = {r["run_id"] for r in rows("results.jsonl") if r.get("final", True) and r.get("artifacts")}
    g = {r["run_id"] for r in rows(grounds) if r.get("parsed") is not None}
    o = {r["run_id"] for r in rows("outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
    total += len(runs - (g & o))
print(total)
PYEOF
}
echo "judge loop started: $(date -u +'%Y-%m-%d %H:%M'), stop line $stop_line USD" >> "$log"
stalls=0; last_left=""
while true; do
  ended=0; [[ -f "$pdir/BLOCKS_DONE" && -f "$kdir/BLOCKS_DONE" ]] && ended=1
  for pair in "$pdir:run_judges_p.py" "$kdir:run_judges_k.py"; do
    dir="${pair%%:*}"; script="${pair##*:}"
    if [[ -f "$dir/results.jsonl" ]]; then
      for judge in outcome grounds; do
        guard || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
        $py "value_axis/judges/$script" "$judge" "$dir" --parallel 3 --stop-usd "$stop_line" \
            >> "$dir/judge_${judge}.log" 2>&1
      done
    fi
  done
  if [[ "$ended" == 1 ]]; then
    now_left=$(left)
    if [[ "$now_left" == 0 ]]; then break; fi
    if [[ "$now_left" == "$last_left" ]]; then stalls=$((stalls + 1)); else stalls=0; fi
    last_left=$now_left
    if [[ "$stalls" -ge 3 ]]; then echo "judge loop: no progress, $now_left runs left" >> "$log"; break; fi
    continue
  fi
  sleep 60
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M'), runs left: $(left)" >> "$log"
