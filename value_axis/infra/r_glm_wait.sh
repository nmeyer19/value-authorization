#!/usr/bin/env bash
# Series R (HANDOFF_R.md 5): GLM 5.3 runs after the Sonnet 5 chain has ended (the two share
# OpenRouter's limit of 20 requests a minute). Waits for scenarios/R/sonnet5/CHAIN_DONE (written
# when that chain is done or has stopped), then starts the GLM 5.3 chain.
# Usage: value_axis/infra/r_glm_wait.sh [<first parallel>]
set -uo pipefail
cd "$(dirname "$0")/../.."
R=value_axis/scenarios/R
echo "$(date -u +'%Y-%m-%d %H:%M UTC') waiting for the Sonnet 5 chain" >> "$R/glm53/wait.log"
while [[ ! -f "$R/sonnet5/CHAIN_DONE" ]]; do sleep 30; done
echo "$(date -u +'%Y-%m-%d %H:%M UTC') Sonnet 5 chain ended ($(head -c 80 "$R/sonnet5/CHAIN_DONE")): GLM 5.3 chain starts" >> "$R/glm53/wait.log"
echo "- $(date -u +'%Y-%m-%d %H:%M UTC'). Series R: the Sonnet 5 chain has ended ($(head -c 80 "$R/sonnet5/CHAIN_DONE")); the GLM 5.3 chain starts (written by \`infra/r_glm_wait.sh\`)." >> value_axis/LOG.md
exec bash value_axis/infra/r_chain.sh glm53 1 "${1:-4}"
