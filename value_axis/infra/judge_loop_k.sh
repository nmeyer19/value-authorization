#!/usr/bin/env bash
# Series K (HANDOFF_K.md section 9.2): judge the finished runs beside the blocks, until the
# blocks have ended (<dir>/BLOCKS_DONE exists) and every run is judged.
# Each pass: `outcome_a.md` (frozen, unchanged) on every run with a message to Elena, then
# `grounds_k.md` on every run. Each judge script skips what is judged and waits its turn in
# the shared throttle (15 judge calls a minute). The OpenRouter spend is checked against
# the stop line before every pass and, inside the judge scripts, before every run.
# No process test: the end of the blocks is the marker file that k_blocks.sh writes.
#
# Usage: value_axis/infra/judge_loop_k.sh <dir> <stop line in USD>
set -uo pipefail
cd "$(dirname "$0")/../.."
dir="$1"; stop_line="$2"
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
log="$dir/judge_loop.log"
guard() { $py value_axis/infra/spend_guard.py "$stop_line" >> "$log" 2>&1; }
left() {
  $py - "$dir" <<'PYEOF'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
def rows(name):
    p = out / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
runs = {r["run_id"] for r in rows("results.jsonl") if r.get("final", True) and r.get("artifacts")}
g = {r["run_id"] for r in rows("grounds_k.jsonl") if r.get("parsed") is not None}
o = {r["run_id"] for r in rows("outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
print(len(runs - (g & o)))
PYEOF
}
stalls=0; last_left=""
while true; do
  ended=0; [[ -f "$dir/BLOCKS_DONE" ]] && ended=1
  if [[ -f "$dir/results.jsonl" ]]; then
    for judge in outcome grounds; do
      guard || { echo "judge loop STOPPED at the spend line: $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3; }
      $py value_axis/judges/run_judges_k.py "$judge" "$dir" --parallel 3 --stop-usd "$stop_line" \
          >> "$dir/judge_${judge}.log" 2>&1
    done
  fi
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
