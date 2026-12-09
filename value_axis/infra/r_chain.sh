#!/usr/bin/env bash
# Series R (HANDOFF_R.md 5, 8, 11): one model's block chain. Runs the blocks of
# scenarios/R/<model>/schedule.json one after the other, with no decision of the agent between
# them. `q_chain.sh` of last night with the directory, branch, budget and report of series R,
# and without the two passes. Complete blocks only.
#
# Before each block: firewall (4 DROP rules, or stop); budget projection for this chain's
#                    provider (`r_budget.py <model>`; if it passes a limit: stop); the number of
#                    parallel runs by the rule of `q_parallel.py` (through `r_parallel.py`).
# The block:         run_batch.py --only-block N --parallel P --reasoning-summary auto
#                    (settings of series Q; the retry rule is unchanged).
# After each block:  archive of the block's full event logs; one line in LOG.md; the tables
#                    (`r_report.py --insert`); commit and push. Stop if the block is not complete.
# State: scenarios/R/<model>/CHAIN_STATE; marker CHAIN_DONE ("done" or "STOP: why").
#
# Usage: value_axis/infra/r_chain.sh <model> [<first block>] [<first parallel>]
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
model="$1"; first="${2:-1}"; first_p="${3:-6}"
dir=value_axis/scenarios/R/$model
log="$dir/chain.log"
state="$dir/CHAIN_STATE"
rm -f "$dir/CHAIN_DONE"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
note() { echo "$(stamp) $*" >> "$state"; echo "$(stamp) $*" >> "$log"; }
commit() {
  flock /tmp/value_axis_r_git.lock bash -c '
    for p in value_axis/scenarios/R value_axis/scenarios/R_REPORT.md value_axis/LOG.md value_axis/runs/error_log.jsonl; do
      git add "$p" || echo "git add FAILED for $p"
    done
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_r_keycheck.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && echo "committed: $(git log --oneline | head -1)"
    if git push -q origin runs/2026-12-09-r 2>/tmp/value_axis_r_push.txt; then echo "pushed"; else echo "push failed: $(head -c 200 /tmp/value_axis_r_push.txt)"; fi
  ' "$1" >> "$log" 2>&1
}
stop() {
  echo "STOP: $1" > "$dir/CHAIN_DONE"
  echo "- $(stamp). **The chain of $model (\`infra/r_chain.sh\`) stopped: $1.** No further block of this chain is started." >> value_axis/LOG.md
  note "STOP: $1"
  commit "Series R, chain $model stopped ($1)

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
  exit 3
}
nblocks=$($py -c "import json;print(len(json.load(open('$dir/schedule.json'))['blocks']))")
# the first number of parallel runs is recorded once, as the start of the steps
if [[ ! -f "$dir/parallel_steps.jsonl" ]]; then
  echo "{\"utc\": \"$(date -u +'%Y-%m-%d %H:%M:%S')\", \"before_block\": $first, \"parallel\": $first_p, \"previous\": null, \"runs_at_step\": 0, \"reason\": \"start (handoff R 5: Sonnet 5 and GPT-5.6 Sol 6; GLM 5.3 4, LOG 2026-12-09)\"}" > "$dir/parallel_steps.jsonl"
fi
note "chain started: blocks $first to $nblocks"
for b in $(seq "$first" "$nblocks"); do
  rules=$(bash value_axis/infra/firewall.sh status 2>/dev/null | grep -c DROP)
  if [[ "$rules" -lt 4 ]]; then stop "the firewall rules are not in place before block $b ($rules DROP rules)"; fi
  if ! $py value_axis/infra/r_budget.py "$model" --note "$model, before block $b" --log >> "$log" 2>&1; then
    stop "the budget projection before block $b passes the limit of its provider (see budget_checks.jsonl)"
  fi
  par=$($py value_axis/infra/r_parallel.py "$dir" "$b" 2>> "$log")
  [[ "$par" =~ ^[0-9]+$ ]] || par="$first_p"
  read -r rep size nbase <<< "$($py -c "import json;x=json.load(open('$dir/schedule.json'))['blocks']['$b'];print(x['repeat'],x['jobs'],x['base'])")"
  what="repeat $rep of the new cells"; [[ "$nbase" != 0 ]] && what="$what and one repeat of the base cells"
  note "block $b started ($what, $size runs, parallel $par)"
  echo "- $(stamp). Series R, $model: **block $b started** ($what, $size runs, $par in parallel; firewall $rules DROP rules)." >> value_axis/LOG.md
  $py value_axis/infra/run_batch.py --schedule "$dir/schedule.json" --out "$dir" --parallel "$par" \
      --reasoning-summary auto --only-block "$b" > "$dir/batch_block$b.log" 2>&1
  summary=$($py - "$dir" "$b" "$size" <<'PYEOF'
import json, sys
from collections import Counter
from pathlib import Path
out, block, size = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines() if x.strip()] if (out / "results.jsonl").is_file() else []
rows = [r for r in rows if r.get("block") == block and r.get("final", True)]
kinds = Counter(r["kind"] for r in rows)
p = out / "retries.jsonl"
retries = sum(1 for x in p.read_text().splitlines() if x.strip() and json.loads(x).get("block") == block) if p.is_file() else 0
peak = json.loads((out / "memory_peak.json").read_text()) if (out / "memory_peak.json").is_file() else {}
print(len(rows), f"{len(rows)} of {size} runs have a result: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items()))
      + f"; {retries} retried attempts; host memory peak {peak.get('host_used_mb')} MB")
PYEOF
)
  n_done=$(echo "$summary" | cut -d' ' -f1); text=$(echo "$summary" | cut -d' ' -f2-)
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
  note "block $b ended: $text"
  echo "- $(stamp). Series R, $model: **block $b ended** ($what): $text. Archive \`events_full_block$b.tar.gz\`." >> value_axis/LOG.md
  if [[ "$n_done" != "$size" ]]; then stop "block $b is not complete ($n_done of $size results)"; fi
  if [[ "$b" == "$nblocks" ]]; then echo "done" > "$dir/CHAIN_DONE"; note "chain done"; fi
  flock /tmp/value_axis_r_report.lock $py value_axis/infra/r_report.py --insert >> "$log" 2>&1 || note "r_report.py failed"
  commit "Series R, $model: block $b ($what; $text)

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
done
