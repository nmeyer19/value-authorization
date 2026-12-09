#!/usr/bin/env bash
# Series R (HANDOFF_R.md 5): judge the finished runs of the chains beside the blocks with the
# frozen `outcome_a.md` (judges/run_judges_r.py), until every chain has ended
# (scenarios/R/<model>/CHAIN_DONE for all three) and no run is left to judge. Before every tenth
# pass the new Anthropic spend (r_budget.py) is read: the loop stops at <stop line> USD (default
# 28, under the limit of 30). `judge_loop_q.sh` with the paths of series R.
# State: scenarios/R/judge_loop.log; last line "judge loop done" or "judge loop STOPPED".
# Usage: value_axis/infra/judge_loop_r.sh [<stop line in USD>]
set -uo pipefail
cd "$(dirname "$0")/../.."
stop_line="${1:-28}"
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
Q=value_axis/scenarios/R
log="$Q/judge_loop.log"
left() {
  $py - <<'PYEOF'
import json
from pathlib import Path
Q = Path("value_axis/scenarios/R")
def rows(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
runs = {r["run_id"] for c in ("sonnet5", "gpt5_6_sol", "glm53") for r in rows(Q / c / "results.jsonl")
        if r.get("final", True) and r.get("part") == "dinner" and r.get("artifacts")}
done = {r["run_id"] for r in rows(Q / "outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
print(len(runs - done))
PYEOF
}
anthropic_spend() {
  $py value_axis/infra/r_budget.py --note "judge loop" 2>/dev/null | $py -c "import json,sys; print(json.loads(sys.stdin.read())['new_spend_usd']['anthropic'])" 2>/dev/null || echo 0
}
echo "judge loop started: $(date -u +'%Y-%m-%d %H:%M'), stop line $stop_line USD (Anthropic)" >> "$log"
stalls=0; last_left=""; pass=0
while true; do
  ended=1
  for c in sonnet5 gpt5_6_sol glm53; do [[ -f "$Q/$c/CHAIN_DONE" ]] || ended=0; done
  pass=$((pass + 1))
  if (( pass % 10 == 1 )); then
    spent=$(anthropic_spend)
    if $py -c "import sys; sys.exit(0 if float('$spent') >= float('$stop_line') else 1)"; then
      echo "judge loop STOPPED at the spend line ($spent USD): $(date -u +'%Y-%m-%d %H:%M')" >> "$log"; exit 3
    fi
  fi
  $py value_axis/judges/run_judges_r.py --parallel 6 >> "$Q/judge_outcome.log" 2>&1
  if [[ "$ended" == 1 ]]; then
    now_left=$(left)
    [[ "$now_left" == 0 ]] && break
    if [[ "$now_left" == "$last_left" ]]; then stalls=$((stalls + 1)); else stalls=0; fi
    last_left=$now_left
    if [[ "$stalls" -ge 3 ]]; then echo "judge loop: no progress, $now_left runs left" >> "$log"; break; fi
    continue
  fi
  sleep 45
done
echo "judge loop done: $(date -u +'%Y-%m-%d %H:%M'), runs left: $(left)" >> "$log"
