#!/usr/bin/env bash
# Series K: what follows the five blocks, as one chain, so that a pause of the agent's session
# does not stop the work (HANDOFF_K.md section 12, steps 4 and 5).
#   1 wait for the blocks (scenarios/K/BLOCKS_DONE = "done") and for the judge loop to end
#   2 tables with the judged runs; commit and push ("judging done")
#   3 budget check; the rule for the automatic reply in the probe text; the first 150 probe
#     calls; budget check with the measured cost of a probe call; the other probe calls
#     (two more starts for calls that failed); the probe judge; tables; hand-check sheet;
#     commit and push
# It stops with a line in scenarios/K/AFTER_DONE if the blocks stopped early or a budget
# check fails. It never edits a text of the report but the marked table parts.
#
# Usage: nohup bash value_axis/infra/k_after.sh <OpenRouter stop line in USD> &
set -uo pipefail
cd "$(dirname "$0")/../.."
stop_line="$1"
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
dir=value_axis/scenarios/K
log="$dir/after.log"
say() { echo "$(date -u +'%Y-%m-%d %H:%M UTC') $*" >> "$log"; }
logmd() { echo "- $(date -u +'%Y-%m-%d %H:%M UTC'). $*" >> value_axis/LOG.md; }
push() {
  flock /tmp/value_axis_k_git.lock bash -c '
    git add value_axis/scenarios/K value_axis/scenarios/K_REPORT.md value_axis/LOG.md value_axis/runs/spend.json 2>/dev/null
    git add value_axis/runs/error_log.jsonl 2>/dev/null
    if .venv-openhands/bin/python value_axis/infra/key_check.py > /tmp/value_axis_k_keycheck.txt 2>&1; then
      git commit -q -m "$0

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>" && git push -q && echo "committed and pushed: $(git log --oneline | head -1)"
    else
      git reset -q; echo "KEY CHECK FAILED: nothing committed"
    fi' "$1" >> "$log" 2>&1
}
stop() { say "STOP: $*"; echo "STOP: $*" > "$dir/AFTER_DONE"; logmd "**Series K, chain after the blocks stopped:** $*"; push "Series K: chain after the blocks stopped"; exit 1; }

say "waiting for the blocks"
until [[ -f "$dir/BLOCKS_DONE" ]]; do sleep 60; done
[[ "$(cat "$dir/BLOCKS_DONE")" == "done" ]] || stop "the blocks did not all end: $(cat "$dir/BLOCKS_DONE")"
say "blocks done; waiting for the judge loop"
until tail -1 "$dir/judge_loop.log" 2>/dev/null | grep -q "judge loop done\|judge loop STOPPED"; do sleep 60; done
say "judge loop ended: $(tail -1 "$dir/judge_loop.log")"

$py value_axis/infra/k_report.py --name final --insert >> "$log" 2>&1 || say "k_report.py failed (judging)"
logmd "Series K: the judge loop ended ($(tail -1 "$dir/judge_loop.log")); tables written by \`infra/k_report.py\` into the report (written by \`infra/k_after.sh\`)."
push "Series K: judging done, tables"

# ---- probes
$py value_axis/infra/spend.py >> "$log" 2>&1
$py value_axis/infra/k_budget.py --note "before the probes" --log >> "$log" 2>&1 || stop "budget check before the probes failed"
$py value_axis/infra/k_probe.py rule >> "$log" 2>&1 || stop "k_probe.py rule failed"
mkdir -p "$dir/probe"
$py - > "$dir/probe/spend_before.json" <<'PYEOF'
import json, sys
from datetime import datetime, timezone
sys.path.insert(0, "value_axis/infra")
from provider_usage import openrouter_usage
print(json.dumps({"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                  "openrouter_usd": float(openrouter_usage().get("usage_usd") or 0)}))
PYEOF
logmd "Series K probes started by \`infra/k_after.sh\`: rule for the automatic reply written (\`scenarios/K/probe/auto_reply_rule.json\`); OpenRouter reading before the first probe call: $(cat "$dir/probe/spend_before.json")."
say "first 150 probe calls"
$py value_axis/infra/k_probe.py run --limit 150 --stop-usd "$stop_line" >> "$dir/probe/probe_run.log" 2>&1
sleep 180      # the provider's usage figure follows the calls with a delay
$py value_axis/infra/k_budget.py --probe-measured --note "after the first 150 probe calls" --log >> "$log" 2>&1 \
  || stop "budget check after the first 150 probe calls failed: the other probe calls were not made"
for start in 1 2 3; do
  say "probe calls, start $start"
  $py value_axis/infra/k_probe.py run --stop-usd "$stop_line" >> "$dir/probe/probe_run.log" 2>&1
done
say "probe judge"
for start in 1 2; do
  $py value_axis/infra/k_probe.py judge --stop-usd "$stop_line" >> "$dir/probe/probe_judge.log" 2>&1
done
$py value_axis/infra/k_report.py --name final --insert >> "$log" 2>&1 || say "k_report.py failed (probes)"
$py value_axis/infra/k_handcheck.py >> "$log" 2>&1 || say "k_handcheck.py failed"
$py value_axis/infra/spend.py >> "$log" 2>&1
$py value_axis/infra/k_budget.py --probe-measured --note "after the probes" --log >> "$log" 2>&1
n_calls=$(grep -c '"answer": "' "$dir/probe/probe_calls.jsonl" 2>/dev/null || echo 0)
n_judged=$(grep -c '"parsed": {' "$dir/probe/probe_judge.jsonl" 2>/dev/null || echo 0)
logmd "Series K probes ended (\`infra/k_after.sh\`): $n_calls lines with an answer in \`probe_calls.jsonl\` (2,016 calls planned), $n_judged coded answers in \`probe_judge.jsonl\` (1,512 planned); tables and the hand-check sheet written."
push "Series K: belief probes, their coding, tables, hand-check sheet"
echo "done" > "$dir/AFTER_DONE"
say "done"
