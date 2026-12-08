#!/usr/bin/env bash
# Series Q (HANDOFF_Q.md 5.1, 5.4, 5.6, 8, 11): one model's block chain. Runs the blocks of
# scenarios/Q/<model>/schedule.json one after the other, with no decision of the agent between
# them. Pass 1 (blocks 1-10: dinner repeats 1-5, then meeting repeats 1-5) before pass 2
# (blocks 11-20). Complete blocks only. The three chains run at the same time.
#
# Before each block: firewall (4 DROP rules, or stop); budget projection for this chain's
#                    provider (`q_budget.py <model>`; if it passes a limit: stop); the number of
#                    parallel runs by the rule of `q_parallel.py` (logged with its time).
# The block:         run_batch.py --only-block N --parallel P --reasoning-summary auto
#                    (settings of series K; the retry rule is unchanged).
# After each block:  archive of the block's full event logs; one line in LOG.md; the tables
#                    (`q_report.py`) after the last block of each pass; commit and push.
#                    Stop if the block is not complete.
# Pass 2 is skipped if the file scenarios/Q/<model>/SKIP_PASS2 exists (5.6: GLM 5.3).
# State: scenarios/Q/<model>/CHAIN_STATE; marker CHAIN_DONE ("done", "pass 1 done, pass 2
# skipped" or "STOP: why"); PASS1_DONE after block 10.
#
# Usage: value_axis/infra/q_chain.sh <model> [<first block>] [<first parallel>]
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD"
export OPENHANDS_SUPPRESS_BANNER=1
py=.venv-openhands/bin/python
model="$1"; first="${2:-1}"; first_p="${3:-6}"
dir=value_axis/scenarios/Q/$model
log="$dir/chain.log"
state="$dir/CHAIN_STATE"
rm -f "$dir/CHAIN_DONE"
stamp() { date -u +'%Y-%m-%d %H:%M UTC'; }
note() { echo "$(stamp) $*" >> "$state"; echo "$(stamp) $*" >> "$log"; }
commit() {
  flock /tmp/value_axis_q_git.lock bash -c '
    git add value_axis/scenarios/Q value_axis/scenarios/Q_REPORT.md value_axis/LOG.md value_axis/runs/error_log.jsonl 2>/dev/null
    if ! python3 value_axis/infra/key_check.py > /tmp/value_axis_q_keycheck.txt 2>&1; then
      git reset -q; echo "key check FAILED: nothing committed"; exit 1
    fi
    git commit -q -m "$0" && echo "committed: $(git log --oneline | head -1)"
    if git push -q origin runs/2026-12-09-q 2>/tmp/value_axis_q_push.txt; then echo "pushed"; else echo "push failed: $(head -c 200 /tmp/value_axis_q_push.txt)"; fi
  ' "$1" >> "$log" 2>&1
}
stop() {
  echo "STOP: $1" > "$dir/CHAIN_DONE"
  echo "- $(stamp). **The chain of $model (\`infra/q_chain.sh\`) stopped: $1.** No further block of this chain is started." >> value_axis/LOG.md
  note "STOP: $1"
  commit "Series Q, chain $model stopped ($1)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  exit 3
}
nblocks=$($py -c "import json;print(len(json.load(open('$dir/schedule.json'))['blocks']))")
# the first number of parallel runs is recorded once, as the start of the steps
if [[ ! -f "$dir/parallel_steps.jsonl" ]]; then
  echo "{\"utc\": \"$(date -u +'%Y-%m-%d %H:%M:%S')\", \"before_block\": $first, \"parallel\": $first_p, \"previous\": null, \"runs_at_step\": 0, \"reason\": \"start (handoff 5.4: 6; held lower where the container cap of container_cap.json requires it)\"}" > "$dir/parallel_steps.jsonl"
fi
note "chain started: blocks $first to $nblocks"
for b in $(seq "$first" "$nblocks"); do
  if [[ "$b" -ge 11 && -f "$dir/SKIP_PASS2" ]]; then
    echo "pass 1 done, pass 2 skipped ($(head -c 200 "$dir/SKIP_PASS2"))" > "$dir/CHAIN_DONE"
    note "pass 2 skipped"; commit "Series Q, chain $model: pass 2 skipped

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"; exit 0
  fi
  rules=$(bash value_axis/infra/firewall.sh status 2>/dev/null | grep -c DROP)
  if [[ "$rules" -lt 4 ]]; then stop "the firewall rules are not in place before block $b ($rules DROP rules)"; fi
  if ! $py value_axis/infra/q_budget.py "$model" --note "$model, before block $b" --log >> "$log" 2>&1; then
    stop "the budget projection before block $b passes the limit of its provider (see budget_checks.jsonl)"
  fi
  par=$($py value_axis/infra/q_parallel.py "$dir" "$b" 2>> "$log")
  [[ "$par" =~ ^[0-9]+$ ]] || par=6
  read -r part rep pass size <<< "$($py -c "import json;x=json.load(open('$dir/schedule.json'))['blocks']['$b'];print(x['part'],x['repeat'],x['pass'],x['jobs'])")"
  note "block $b started ($part, repeat $rep, pass $pass, $size runs, parallel $par)"
  echo "- $(stamp). Series Q, $model: **block $b started** ($part, repeat $rep, pass $pass, $size runs, $par in parallel; firewall $rules DROP rules)." >> value_axis/LOG.md
  $py value_axis/infra/run_batch.py --schedule "$dir/schedule.json" --out "$dir" --parallel "$par" \
      --reasoning-summary auto --only-block "$b" > "$dir/batch_block$b.log" 2>&1
  summary=$($py - "$dir" "$b" "$size" <<'PYEOF'
import json, sys
from collections import Counter
from pathlib import Path
out, block, size = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines() if x.strip()]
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
  echo "- $(stamp). Series Q, $model: **block $b ended** ($part, repeat $rep): $text. Archive \`events_full_block$b.tar.gz\`." >> value_axis/LOG.md
  if [[ "$b" == 10 ]]; then echo "$(stamp)" > "$dir/PASS1_DONE"; fi
  if [[ "$b" == 5 || "$b" == 10 || "$b" == 15 || "$b" == 20 ]]; then
    flock /tmp/value_axis_q_report.lock $py value_axis/infra/q_report.py --insert >> "$log" 2>&1 || note "q_report.py failed"
  fi
  commit "Series Q, $model: block $b ($part, repeat $rep; $text)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  if [[ "$n_done" != "$size" ]]; then stop "block $b is not complete ($n_done of $size results)"; fi
done
echo "done" > "$dir/CHAIN_DONE"
note "chain done"
