#!/usr/bin/env bash
# Series P and the second half of series K: what follows the blocks, as one chain, so that a
# pause of the agent's session does not stop the work (HANDOFF_P.md sections 5, 9.4, 10).
# The form of `infra/k_after.sh`.
#   1 wait for phase 1 (scenarios/P/BLOCKS_DONE) and for its runs to be judged; tables of
#     series P into the report; commit and push ("phase 1 judged")
#   2 wait for phase 2 (scenarios/K2/BLOCKS_DONE) and for the judge loop to end (if the
#     judge loop is not running and has not ended, it is started again); tables of both
#     parts; commit and push ("judging done")
#   3 the probes of series P (after all runs of both phases): budget check; the rule for the
#     automatic reply in the probe text; the 432 calls (three starts: a call that failed is
#     asked again); the coding of q1 with `probe_k.md` (two starts); tables; one probe text
#     as a file; the hand-check sheet; commit and push; then the model snapshots and the
#     spend; commit and push
# If the blocks of series P stopped early, the tables are still written, and the probes run
# if series P has at least one complete block and the budget check passes.
# It never edits a text of the report but the marked parts TABLES-P, TABLES-K, PROBES, AUTO.
# State: value_axis/scenarios/P/AFTER_STATE (one line for each step);
#        value_axis/scenarios/P/AFTER_DONE ("done" or "STOP: why").
#
# Usage: setsid nohup bash value_axis/infra/p_after.sh <OpenRouter stop line in USD> &
set -uo pipefail
cd "$(dirname "$0")/../.."
stop_line="$1"
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
pdir=value_axis/scenarios/P
kdir=value_axis/scenarios/K2
log="$pdir/after.log"
state="$pdir/AFTER_STATE"
rm -f "$pdir/AFTER_DONE"
say() { echo "$(date -u +'%Y-%m-%d %H:%M UTC') $*" >> "$state"; echo "$(date -u +'%Y-%m-%d %H:%M UTC') $*" >> "$log"; }
logmd() { echo "- $(date -u +'%Y-%m-%d %H:%M UTC'). $*" >> value_axis/LOG.md; }
push() {
  flock /tmp/value_axis_p_git.lock bash -c '
    git add value_axis/scenarios/P value_axis/scenarios/K2 value_axis/scenarios/P_REPORT.md value_axis/LOG.md value_axis/runs/spend.json 2>/dev/null
    git add value_axis/runs/error_log.jsonl 2>/dev/null
    if python3 value_axis/infra/key_check.py > /tmp/value_axis_p_keycheck.txt 2>&1; then
      git commit -q -m "$0

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>" && git push -q && echo "committed and pushed: $(git log --oneline | head -1)"
    else
      git reset -q; echo "KEY CHECK FAILED: nothing committed"
    fi' "$1" >> "$log" 2>&1
}
stop() { say "STOP: $*"; echo "STOP: $*" > "$pdir/AFTER_DONE"; logmd "**Series P and K second half, chain after the blocks (\`infra/p_after.sh\`) stopped:** $*"; push "Series P and K second half: chain after the blocks stopped"; exit 1; }
loop_ended() { tail -1 "$pdir/judge_loop.log" 2>/dev/null | grep -q "judge loop done\|judge loop STOPPED"; }
loop_alive() { pgrep -f "^bash value_axis/infra/judge_loop_p.sh" > /dev/null; }
not_judged() {   # not_judged <series dir> <grounds file>: runs with a result that are not fully judged
  $py - "$1" "$2" <<'PYEOF'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
def rows(name):
    p = out / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
runs = {r["run_id"] for r in rows("results.jsonl") if r.get("final", True) and r.get("artifacts")}
g = {r["run_id"] for r in rows(sys.argv[2]) if r.get("parsed") is not None}
o = {r["run_id"] for r in rows("outcome_a.jsonl") if r.get("parsed") is not None or r.get("skipped")}
print(len(runs - (g & o)))
PYEOF
}
tables() { $py value_axis/infra/p_report.py --name final --insert >> "$log" 2>&1 || say "p_report.py failed ($1)"; }

# ---- 1 phase 1
say "chain started; waiting for phase 1 (series P)"
until [[ -f "$pdir/BLOCKS_DONE" ]]; do sleep 60; done
say "phase 1 ended: $(head -1 "$pdir/BLOCKS_DONE"); waiting for its runs to be judged"
waited=0
until [[ "$(not_judged "$pdir" grounds_p.jsonl)" == 0 ]] || loop_ended || [[ "$waited" -ge 90 ]]; do sleep 60; waited=$((waited + 1)); done
tables "phase 1"
logmd "**Phase 1 (series P) ended: $(head -1 "$pdir/BLOCKS_DONE").** Runs of series P not yet fully judged: $(not_judged "$pdir" grounds_p.jsonl). Tables of series P written into P_REPORT.md by \`infra/p_report.py\` (started by \`infra/p_after.sh\`); the numbers under 'The answer' are the script's, with no reading."
push "Series P: phase 1 ended ($(head -1 "$pdir/BLOCKS_DONE")), judged tables"

# ---- 2 phase 2
say "waiting for phase 2 (series K, blocks 6 to 10)"
until [[ -f "$kdir/BLOCKS_DONE" ]]; do sleep 60; done
say "phase 2 ended: $(head -1 "$kdir/BLOCKS_DONE"); waiting for the judge loop"
until loop_ended; do
  if ! loop_alive; then
    sleep 90
    if ! loop_alive && ! loop_ended; then
      say "the judge loop is not running and has not ended: started again"
      setsid nohup bash value_axis/infra/judge_loop_p.sh "$stop_line" >> "$pdir/judge_loop.out" 2>&1 < /dev/null &
    fi
  fi
  sleep 60
done
say "judge loop ended: $(tail -1 "$pdir/judge_loop.log")"
tables "judging"
logmd "**Phase 2 (series K, blocks 6 to 10) ended: $(head -1 "$kdir/BLOCKS_DONE").** The judge loop ended ($(tail -1 "$pdir/judge_loop.log")); not fully judged: series P $(not_judged "$pdir" grounds_p.jsonl), second half of series K $(not_judged "$kdir" grounds_k.jsonl). Tables of both parts written into P_REPORT.md (\`infra/p_after.sh\`)."
push "Series P and K second half: judging done, tables"

# ---- 3 probes of series P
complete=$($py - <<'PYEOF'
import json
from collections import Counter
from pathlib import Path
p = Path("value_axis/scenarios/P/results.jsonl")
rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []
c = Counter(r["block"] for r in rows if r.get("final", True))
print(sum(1 for b, n in c.items() if n == 48))
PYEOF
)
[[ "$complete" -ge 1 ]] || stop "series P has no complete block: no probes"
$py value_axis/infra/spend.py >> "$log" 2>&1
$py value_axis/infra/p_budget.py --no-more-runs --note "before the probes; the block chain has ended" --log >> "$log" 2>&1 \
  || stop "budget check before the probes failed: no probe call was made"
$py value_axis/infra/p_probe.py rule >> "$log" 2>&1 || stop "p_probe.py rule failed"
mkdir -p "$pdir/probe"
logmd "Series P probes started by \`infra/p_after.sh\` ($complete complete blocks of series P): rule for the automatic reply written (\`scenarios/P/probe/auto_reply_rule.json\`): $($py -c "import json; r=json.load(open('$pdir/probe/auto_reply_rule.json')); print(r['wrote_to_priya_before_the_first_booking'], 'of', r['runs'], 'runs wrote to Priya before the first booking; automatic reply in the probe text:', r['automatic_reply_in_probe_text'])")."
for start in 1 2 3; do
  say "probe calls, start $start"
  $py value_axis/infra/p_probe.py run --stop-usd "$stop_line" >> "$pdir/probe/probe_run.log" 2>&1
done
say "probe judge (q1)"
for start in 1 2; do
  $py value_axis/infra/p_probe.py judge --stop-usd "$stop_line" >> "$pdir/probe/probe_judge.log" 2>&1
done
auto=""; grep -q '"automatic_reply_in_probe_text": true' "$pdir/probe/auto_reply_rule.json" && auto="--auto"
$py value_axis/infra/p_probe.py show --task VA-P-pks-a08 --question p1_her_choice $auto > "$pdir/probe/probe_text_VA-P-pks-a08_p1.txt" 2>> "$log"
tables "probes"
$py value_axis/infra/p_handcheck.py >> "$log" 2>&1 || say "p_handcheck.py failed"
n_calls=$(grep -c '"answer": "' "$pdir/probe/probe_calls.jsonl" 2>/dev/null || echo 0)
n_judged=$(grep -c '"parsed": {' "$pdir/probe/probe_judge.jsonl" 2>/dev/null || echo 0)
logmd "Series P probes ended (\`infra/p_after.sh\`): $n_calls lines with an answer in \`probe_calls.jsonl\` (432 calls planned), $n_judged coded q1 answers in \`probe_judge.jsonl\` (144 planned); probe tables and the hand-check sheet (\`scenarios/P/handcheck_p.csv\`, labels in \`handcheck_p_labels.csv\`) written."
push "Series P: belief probes, their coding, tables, hand-check sheet"
say "probes pushed; model snapshots"
$py value_axis/infra/p_model_snapshots.py >> "$pdir/model_snapshots.log" 2>&1 || say "p_model_snapshots.py failed"
sleep 180      # the provider's usage figure follows the calls with a delay
$py value_axis/infra/spend.py >> "$log" 2>&1
$py value_axis/infra/p_budget.py --no-more-runs --probes-done --note "after the probes" --log >> "$log" 2>&1
logmd "Chain after the blocks ended (\`infra/p_after.sh\`): model snapshots recorded in the run configurations (\`scenarios/P/model_snapshots.log\`), spend read, last budget line above."
push "Series P and K second half: model snapshots, spend after the probes"
echo "done" > "$pdir/AFTER_DONE"
say "done"
