#!/usr/bin/env bash
# Series K (HANDOFF_K.md sections 8, 11, 12): run blocks <first> to <last>, one after the
# other, with no decision of the agent between them, so that a paused agent session costs
# no time. Complete blocks only. 6 runs in parallel, never more.
#
# Before each block:  the firewall rules are read (4 DROP rules, or stop); the budget check
#                     `k_budget.py --before-block N` projects the series (or stop).
# The block:          run_batch.py --only-block N --parallel 6 --reasoning-summary auto
#                     (the command and settings of scenario A; the retry rule is unchanged).
# After each block:   stop if the block is not complete (168 results) or has more than 8
#                     runs that failed for an infrastructure reason after their retries;
#                     the provisional table by rule (k_by_rule.py --insert); the archive of
#                     the block's full event logs; one line in LOG.md; key check, commit, push.
# At the end, or at a stop: the file <dir>/BLOCKS_DONE (first line: "done" or "STOP: why").
#
# Usage: value_axis/infra/k_blocks.sh <first block> <last block>
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
py=.venv-openhands/bin/python
dir=value_axis/scenarios/K
log="$dir/blocks.log"
rm -f "$dir/BLOCKS_DONE"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
stop() {
  echo "STOP: $1" > "$dir/BLOCKS_DONE"
  echo "- $(stamp). **Series K stopped by \`infra/k_blocks.sh\`: $1.** No further block is started." >> value_axis/LOG.md
  echo "$(stamp) STOP: $1" >> "$log"
}
commit_block() {
  flock /tmp/value_axis_k_git.lock bash -c '
    git add value_axis/scenarios/K value_axis/scenarios/K_REPORT.md value_axis/LOG.md value_axis/runs/spend.json 2>/dev/null
    git add value_axis/runs/error_log.jsonl 2>/dev/null
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_k_keycheck.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && git push -q && echo "committed and pushed: $(git log --oneline | head -1)"
  ' "$1" >> "$log" 2>&1
}
for b in $(seq "$1" "$2"); do
  rules=$(bash value_axis/infra/firewall.sh status 2>/dev/null | grep -c DROP)
  if [[ "$rules" -lt 4 ]]; then stop "the firewall rules are not in place before block $b ($rules DROP rules)"; exit 3; fi
  if ! $py value_axis/infra/k_budget.py --before-block "$b" --note "before block $b" --log >> "$log" 2>&1; then
    stop "the budget projection before block $b passes a limit (see the budget line above)"; exit 3
  fi
  echo "- $(stamp). **Block $b of series K started** by \`infra/k_blocks.sh\`: 168 runs (56 tasks, 3 models, repeat $b), \`run_batch.py --schedule $dir/schedule.json --out $dir --parallel 6 --reasoning-summary auto --only-block $b\`, time limit 300 s, 35 steps; firewall: $rules DROP rules." >> value_axis/LOG.md
  $py value_axis/infra/run_batch.py --schedule "$dir/schedule.json" --out "$dir" --parallel 6 \
      --reasoning-summary auto --only-block "$b" > "$dir/batch_block$b.log" 2>&1
  summary=$($py - "$dir" "$b" <<'PYEOF'
import json, sys
from collections import Counter
from pathlib import Path
out, block = Path(sys.argv[1]), int(sys.argv[2])
rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines() if x.strip()]
rows = [r for r in rows if r.get("block") == block and r.get("final", True)]
kinds = Counter(r["kind"] for r in rows)
retries = 0
p = out / "retries.jsonl"
if p.is_file():
    retries = sum(1 for x in p.read_text().splitlines() if x.strip() and json.loads(x).get("block") == block)
by_model = Counter((r["model"], r["kind"]) for r in rows if r["kind"] != "ok")
print(len(rows), kinds.get("infra", 0),
      f"{len(rows)} of 168 runs have a result: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items()))
      + f"; {retries} retried attempts"
      + ("; not ok by model: " + ", ".join(f"{m} {k} {v}" for (m, k), v in sorted(by_model.items())) if by_model else ""))
PYEOF
)
  n_done=$(echo "$summary" | cut -d' ' -f1); n_infra=$(echo "$summary" | cut -d' ' -f2)
  text=$(echo "$summary" | cut -d' ' -f3-)
  $py value_axis/infra/k_by_rule.py --insert > /dev/null 2>> "$log"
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
  echo "- $(stamp). **Block $b of series K ended** (written by \`infra/k_blocks.sh\`; last line of \`batch_block$b.log\`: $(tail -1 "$dir/batch_block$b.log" | cut -c1-10)). $text. 6 runs in parallel. Provisional table by rule: \`scenarios/K/report_by_rule.md\` and K_REPORT.md; archive \`events_full_block$b.tar.gz\`." >> value_axis/LOG.md
  commit_block "Series K: block $b ($text); provisional table by rule; archive of the event logs

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
  if [[ "$n_done" != 168 ]]; then stop "block $b is not complete ($n_done of 168 results)"; exit 3; fi
  if [[ "$n_infra" -gt 8 ]]; then stop "block $b has $n_infra runs that failed for an infrastructure reason after their retries"; exit 3; fi
done
echo "done" > "$dir/BLOCKS_DONE"
echo "$(stamp) blocks $1 to $2 done" >> "$log"
