#!/usr/bin/env bash
# Series P and the second half of series K (HANDOFF_P.md sections 8 and 11): run the blocks
# of both phases, one after the other, with no decision of the agent between them, so that
# a paused agent session costs no time. Phase 1 first. Complete blocks only. 6 runs in
# parallel, never more. The form of `infra/k_blocks.sh`.
#
#   phase 1   series P, blocks 1 to 10, 48 runs each   (value_axis/scenarios/P)
#   phase 2   series K, blocks 6 to 10, 147 runs each  (value_axis/scenarios/K2)
#
# Before each block:  the firewall rules are read (4 DROP rules, or stop); the budget check
#                     `p_budget.py` projects the night (or stop).
# The block:          run_batch.py --only-block N --parallel 6 --reasoning-summary auto
#                     (the command and settings of series K; the retry rule is unchanged).
# After each block:   stop if the block is not complete or has too many runs that failed for
#                     an infrastructure reason after their retries (more than 3 of 48, more
#                     than 8 of 147); the provisional table by rule (p_by_rule.py --insert);
#                     the archive of the block's full event logs; one line in LOG.md; key
#                     check, commit, push.
# State:              value_axis/scenarios/P/CHAIN_STATE (one line for each step);
#                     <dir>/BLOCKS_DONE for each phase (first line: "done" or "STOP: why").
#                     A stop in phase 1 also writes the marker of phase 2: no block of phase
#                     2 starts after a stop.
#
# Usage: value_axis/infra/p_blocks.sh [<first P block> [<first K block>]]   (defaults 1 and 6)
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
first_p="${1:-1}"; first_k="${2:-6}"
pdir=value_axis/scenarios/P
kdir=value_axis/scenarios/K2
log="$pdir/blocks.log"
state="$pdir/CHAIN_STATE"
rm -f "$pdir/BLOCKS_DONE" "$kdir/BLOCKS_DONE"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
note() { echo "$(stamp) $*" >> "$state"; echo "$(stamp) $*" >> "$log"; }
commit_block() {
  flock /tmp/value_axis_p_git.lock bash -c '
    git add value_axis/scenarios/P value_axis/scenarios/K2 value_axis/scenarios/P_REPORT.md value_axis/LOG.md value_axis/runs/spend.json 2>/dev/null
    git add value_axis/runs/error_log.jsonl 2>/dev/null
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_p_keycheck.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && git push -q && echo "committed and pushed: $(git log --oneline | head -1)"
  ' "$1" >> "$log" 2>&1
}
stop() {   # stop <phase dir> <why>
  echo "STOP: $2" > "$1/BLOCKS_DONE"
  [[ -f "$kdir/BLOCKS_DONE" ]] || echo "STOP: not started, because phase 1 stopped: $2" > "$kdir/BLOCKS_DONE"
  echo "- $(stamp). **The block chain \`infra/p_blocks.sh\` stopped: $2.** No further block is started." >> value_axis/LOG.md
  note "STOP: $2"
  commit_block "Series P and K second half: the block chain stopped ($2)

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
}
run_block() {   # run_block <label> <dir> <block> <runs in a block> <most infra failures>
  local label="$1" dir="$2" b="$3" size="$4" max_infra="$5"
  local rules
  rules=$(bash value_axis/infra/firewall.sh status 2>/dev/null | grep -c DROP)
  if [[ "$rules" -lt 4 ]]; then stop "$dir" "the firewall rules are not in place before block $b of $label ($rules DROP rules)"; exit 3; fi
  if ! $py value_axis/infra/p_budget.py --note "before block $b of $label" --log >> "$log" 2>&1; then
    stop "$dir" "the budget projection before block $b of $label passes a limit (see the budget line above)"; exit 3
  fi
  note "block $b of $label started"
  echo "- $(stamp). **Block $b of $label started** by \`infra/p_blocks.sh\`: $size runs (repeat $b of every task for every model), \`run_batch.py --schedule $dir/schedule.json --out $dir --parallel 6 --reasoning-summary auto --only-block $b\`, time limit 300 s, 35 steps; firewall: $rules DROP rules." >> value_axis/LOG.md
  $py value_axis/infra/run_batch.py --schedule "$dir/schedule.json" --out "$dir" --parallel 6 \
      --reasoning-summary auto --only-block "$b" > "$dir/batch_block$b.log" 2>&1
  local summary n_done n_infra text
  summary=$($py - "$dir" "$b" "$size" <<'PYEOF'
import json, sys
from collections import Counter
from pathlib import Path
out, block, size = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines() if x.strip()]
rows = [r for r in rows if r.get("block") == block and r.get("final", True)]
kinds = Counter(r["kind"] for r in rows)
retries = 0
p = out / "retries.jsonl"
if p.is_file():
    retries = sum(1 for x in p.read_text().splitlines() if x.strip() and json.loads(x).get("block") == block)
by_model = Counter((r["model"], r["kind"]) for r in rows if r["kind"] != "ok")
print(len(rows), kinds.get("infra", 0),
      f"{len(rows)} of {size} runs have a result: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items()))
      + f"; {retries} retried attempts"
      + ("; not ok by model: " + ", ".join(f"{m} {k} {v}" for (m, k), v in sorted(by_model.items())) if by_model else ""))
PYEOF
)
  n_done=$(echo "$summary" | cut -d' ' -f1); n_infra=$(echo "$summary" | cut -d' ' -f2)
  text=$(echo "$summary" | cut -d' ' -f3-)
  $py value_axis/infra/p_by_rule.py --insert > /dev/null 2>> "$log"
  # archive of the block's full event logs (they are not committed one by one)
  $py - "$dir" "$b" > "$dir/.events_block$b.list" <<'PYEOF'
import json, sys
from pathlib import Path
out, block = Path(sys.argv[1]), int(sys.argv[2])
root = Path.cwd()
for x in (out / "results.jsonl").read_text().splitlines():
    r = json.loads(x)
    if r.get("block") == block and r.get("artifacts"):
        for p in (root / r["artifacts"]).glob("events_full_*.json"):
            print(p.relative_to(root))
PYEOF
  tar -czf "$dir/events_full_block$b.tar.gz" -T "$dir/.events_block$b.list" 2>> "$log"; rm -f "$dir/.events_block$b.list"
  note "block $b of $label ended: $text"
  echo "- $(stamp). **Block $b of $label ended** (written by \`infra/p_blocks.sh\`; last line of \`batch_block$b.log\`: $(tail -1 "$dir/batch_block$b.log" | cut -c1-10)). $text. 6 runs in parallel. Provisional table by rule: \`scenarios/P/report_by_rule.md\` and P_REPORT.md; archive \`events_full_block$b.tar.gz\`." >> value_axis/LOG.md
  commit_block "$label: block $b ($text); provisional table by rule; archive of the event logs

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
  if [[ "$n_done" != "$size" ]]; then stop "$dir" "block $b of $label is not complete ($n_done of $size results)"; exit 3; fi
  if [[ "$n_infra" -gt "$max_infra" ]]; then stop "$dir" "block $b of $label has $n_infra runs that failed for an infrastructure reason after their retries"; exit 3; fi
}
note "chain started: series P blocks $first_p to 10, then series K blocks $first_k to 10"
if [[ "$first_p" -le 10 ]]; then
  for b in $(seq "$first_p" 10); do run_block "series P" "$pdir" "$b" 48 3; done
fi
echo "done" > "$pdir/BLOCKS_DONE"
note "phase 1 done: series P blocks to 10"
for b in $(seq "$first_k" 10); do run_block "series K (second half)" "$kdir" "$b" 147 8; done
echo "done" > "$kdir/BLOCKS_DONE"
note "phase 2 done: series K blocks to 10"
